//! Phase 0 streaming spike (throwaway code).
//!
//! screen (or synthetic scroll) -> OpenH264 -> str0m WebRTC -> emulated link -> OpenH264 decode
//!
//! Both peers run in this process over loopback UDP, with an in-process link emulator
//! (bandwidth cap, delay, random loss, drop-tail queue) between them. One process means
//! one clock, so capture-to-decode latency is measured exactly. Display time is not included.
//!
//! Usage: stream-spike [lan|broadband|slow|very-slow] [screen|synthetic] [seconds]

use std::collections::HashMap;
use std::net::{SocketAddr, UdpSocket};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::mpsc::{Receiver, SyncSender, TryRecvError, sync_channel};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use openh264::OpenH264API;
use openh264::decoder::Decoder;
use openh264::encoder::{BitRate, Encoder, EncoderConfig, FrameRate, RateControlMode, UsageType};
use openh264::formats::{YUVBuffer, YUVSource};
use str0m::bwe::{Bitrate, BweKind};
use str0m::change::{SdpAnswer, SdpOffer};
use str0m::format::Codec;
use str0m::media::{Direction, KeyframeRequestKind, MediaKind, MediaTime, Mid};
use str0m::net::{Protocol, Receive};
use str0m::{Candidate, Event, Input, Output, Rtc};

const W: usize = 1920;
const H: usize = 1080;
const MAX_FPS: u64 = 30;

// ---------- link emulation ----------

#[derive(Clone, Copy)]
struct Link {
    name: &'static str,
    bps: Option<u64>,
    one_way: Duration,
    loss: f64,
    queue: Duration,
}

fn link(name: &str) -> Link {
    let ms = Duration::from_millis;
    match name {
        "lan" => Link { name: "lan", bps: None, one_way: ms(1), loss: 0.0, queue: ms(50) },
        "broadband" => Link { name: "broadband", bps: Some(5_000_000), one_way: ms(15), loss: 0.001, queue: ms(100) },
        "slow" => Link { name: "slow", bps: Some(1_000_000), one_way: ms(40), loss: 0.005, queue: ms(200) },
        "very-slow" => Link { name: "very-slow", bps: Some(256_000), one_way: ms(150), loss: 0.01, queue: ms(400) },
        other => panic!("unknown link profile {other}"),
    }
}

#[derive(Default)]
struct LinkStats {
    bytes: AtomicU64,
    lost: AtomicU64,
    overflow: AtomicU64,
}

/// One direction of the emulated link: packets arriving on `inp` leave from `out` to `to`.
fn run_link(inp: UdpSocket, out: UdpSocket, to: Arc<Mutex<Option<SocketAddr>>>, l: Link, stats: Arc<LinkStats>, seed: u64) {
    let (tx, rx) = sync_channel::<(Instant, Vec<u8>)>(100_000);
    let to2 = to.clone();
    thread::spawn(move || {
        for (release, pkt) in rx {
            let now = Instant::now();
            if release > now {
                thread::sleep(release - now);
            }
            if let Some(dst) = *to2.lock().unwrap() {
                let _ = out.send_to(&pkt, dst);
            }
        }
    });
    let mut rng = seed;
    let mut next_free = Instant::now();
    let mut buf = [0u8; 2000];
    loop {
        let Ok((n, _)) = inp.recv_from(&mut buf) else { continue };
        let now = Instant::now();
        // xorshift64: good enough for loss decisions
        rng ^= rng << 13;
        rng ^= rng >> 7;
        rng ^= rng << 17;
        if (rng as f64 / u64::MAX as f64) < l.loss {
            stats.lost.fetch_add(1, Relaxed);
            continue;
        }
        let start = next_free.max(now);
        if let Some(bps) = l.bps {
            if start - now > l.queue {
                stats.overflow.fetch_add(1, Relaxed);
                continue;
            }
            next_free = start + Duration::from_secs_f64((n as f64 + 28.0) * 8.0 / bps as f64);
        } else {
            next_free = now;
        }
        stats.bytes.fetch_add(n as u64, Relaxed);
        let _ = tx.send((next_free + l.one_way, buf[..n].to_vec()));
    }
}

// ---------- frame sources ----------

struct RawFrame {
    yuv: YUVBuffer,
    captured: Instant,
}

/// Worst-case office workload: a full-width text-like pattern scrolling every frame.
fn synthetic_source(tx: SyncSender<RawFrame>, dropped: Arc<AtomicU64>) {
    let mut t = 0usize;
    let mut i420 = vec![0u8; W * H * 3 / 2];
    loop {
        let tick = Instant::now();
        let (y, uv) = i420.split_at_mut(W * H);
        for row in 0..H {
            let src_row = row + t * 4; // scroll 4 px per frame
            let line = (src_row / 24) % 1000;
            let in_glyph_band = src_row % 24 < 14;
            for col in 0..W {
                // word-like runs of 6x14 px "letters" with 3 px gaps; every 5th cell is a space
                let cell = col / 9;
                let glyph = in_glyph_band && col > 80 && col < 80 + 9 * (60 + (line * 37) % 120) && col % 9 < 6 && (cell * 7 + line * 13) % 5 != 0;
                y[row * W + col] = if glyph { 30 } else { 235 };
            }
        }
        uv.fill(128);
        let yuv = YUVBuffer::from_vec(i420.clone(), W, H);
        if tx.try_send(RawFrame { yuv, captured: Instant::now() }).is_err() {
            dropped.fetch_add(1, Relaxed);
        }
        t += 1;
        let frame = Duration::from_micros(1_000_000 / MAX_FPS);
        if let Some(rest) = frame.checked_sub(tick.elapsed()) {
            thread::sleep(rest);
        }
    }
}

mod screen {
    use super::*;
    use screencapturekit::cm::{CMSampleBufferExt, CMTime, SCFrameStatus};
    use screencapturekit::cv::CVPixelBufferLockFlags;
    use screencapturekit::prelude::*;

    struct Handler {
        tx: SyncSender<RawFrame>,
        dropped: Arc<AtomicU64>,
        idle: Arc<AtomicU64>,
    }

    impl SCStreamOutputTrait for Handler {
        fn did_output_sample_buffer(&self, sample: CMSampleBuffer, ty: SCStreamOutputType) {
            if !matches!(ty, SCStreamOutputType::Screen) {
                return;
            }
            if sample.frame_status() != Some(SCFrameStatus::Complete) {
                // Idle = nothing changed on screen: nothing to encode, nothing to send.
                self.idle.fetch_add(1, Relaxed);
                return;
            }
            let captured = Instant::now();
            let Some(pb) = sample.pixel_buffer() else { return };
            let Ok(g) = pb.lock(CVPixelBufferLockFlags::READ_ONLY) else { return };
            // NV12 from ScreenCaptureKit (GPU converts colour), deinterleaved to I420 for OpenH264.
            let (w, h) = (g.width(), g.height());
            let (ys, uvs) = (g.bytes_per_row_of_plane(0), g.bytes_per_row_of_plane(1));
            let (Some(yp), Some(uvp)) = (g.base_address_of_plane(0), g.base_address_of_plane(1)) else { return };
            let (yp, uvp) = unsafe { (std::slice::from_raw_parts(yp, ys * h), std::slice::from_raw_parts(uvp, uvs * h / 2)) };
            let mut i420 = vec![0u8; w * h * 3 / 2];
            let (dy, duv) = i420.split_at_mut(w * h);
            let (du, dv) = duv.split_at_mut(w * h / 4);
            for row in 0..h {
                dy[row * w..(row + 1) * w].copy_from_slice(&yp[row * ys..row * ys + w]);
            }
            for row in 0..h / 2 {
                let src = &uvp[row * uvs..row * uvs + w];
                for x in 0..w / 2 {
                    du[row * w / 2 + x] = src[2 * x];
                    dv[row * w / 2 + x] = src[2 * x + 1];
                }
            }
            let yuv = YUVBuffer::from_vec(i420, w, h);
            if self.tx.try_send(RawFrame { yuv, captured }).is_err() {
                self.dropped.fetch_add(1, Relaxed);
            }
        }
    }

    pub fn start(tx: SyncSender<RawFrame>, dropped: Arc<AtomicU64>, idle: Arc<AtomicU64>) -> SCStream {
        let content = SCShareableContent::get().expect("Screen Recording permission (System Settings > Privacy & Security)");
        let display = content.displays().into_iter().next().expect("a display");
        let filter = SCContentFilter::create().with_display(&display).with_excluding_windows(&[]).build().unwrap();
        let config = SCStreamConfiguration::new()
            .with_width(W as u32)
            .with_height(H as u32)
            .with_pixel_format(PixelFormat::YCbCr_420v)
            .with_shows_cursor(false) // the real product sends the cursor separately
            .with_minimum_frame_interval(&CMTime::new(1, MAX_FPS as i32))
            .with_queue_depth(3);
        let mut stream = SCStream::new(&filter, &config).unwrap();
        stream.add_output_handler(Handler { tx, dropped, idle }, SCStreamOutputType::Screen).unwrap();
        stream.start_capture().expect("start capture");
        stream
    }
}

// ---------- encoder ----------

struct Encoded {
    rtp: MediaTime,
    at: Instant,
    data: Vec<u8>,
}

#[derive(Default)]
struct Shared {
    estimate_bps: AtomicU64,
    target_bps: AtomicU64,
    fps: AtomicU64,
    keyframe_wanted: AtomicBool,
    keyframes: AtomicU64,
    scale: AtomicU64,
    enc_in: AtomicU64,
    enc_out: AtomicU64,
    enc_bytes: AtomicU64,
    enc_us: AtomicU64,
    capture_times: Mutex<HashMap<u64, Instant>>,
}

/// ponytail: 3-step frame-rate ladder from the bandwidth estimate. The real product should
/// pick fps and resolution together from a measured quality model.
fn fps_for(bps: u64) -> u64 {
    match bps {
        b if b >= 2_000_000 => 30,
        b if b >= 600_000 => 15,
        _ => 5,
    }
}

/// ponytail: resolution ladder with integer box downscale (1080p, 540p, 360p).
/// The real product needs a smarter scaler and idle refinement so text stays readable.
fn scale_for(bps: u64) -> usize {
    match bps {
        b if b >= 1_200_000 => 1,
        b if b >= 300_000 => 2,
        _ => 3,
    }
}

fn box_downscale(src: &YUVBuffer, k: usize) -> YUVBuffer {
    let (w, h) = src.dimensions();
    let (sy, su, _) = src.strides();
    let (dw, dh) = ((w / k) & !1, (h / k) & !1);
    let mut out = vec![0u8; dw * dh * 3 / 2];
    let plane = |inp: &[u8], stride: usize, ow: usize, oh: usize, dst: &mut [u8]| {
        for y in 0..oh {
            for x in 0..ow {
                let mut acc = 0u32;
                for dy in 0..k {
                    let row = &inp[(y * k + dy) * stride..];
                    for dx in 0..k {
                        acc += row[x * k + dx] as u32;
                    }
                }
                dst[y * ow + x] = (acc / (k * k) as u32) as u8;
            }
        }
    };
    let (yp, uvp) = out.split_at_mut(dw * dh);
    let (up, vp) = uvp.split_at_mut(dw * dh / 4);
    plane(src.y(), sy, dw, dh, yp);
    plane(src.u(), su, dw / 2, dh / 2, up);
    plane(src.v(), su, dw / 2, dh / 2, vp);
    YUVBuffer::from_vec(out, dw, dh)
}

fn run_encoder(rx: Receiver<RawFrame>, out: SyncSender<Encoded>, sh: Arc<Shared>, start: Instant) {
    let initial = 300_000u32;
    let cfg = EncoderConfig::new()
        .usage_type(UsageType::ScreenContentRealTime)
        .rate_control_mode(RateControlMode::Bitrate)
        .bitrate(BitRate::from_bps(initial))
        .max_frame_rate(FrameRate::from_hz(MAX_FPS as f32))
        .skip_frames(false); // the spike caps frame rate itself
    let mut enc = Encoder::with_api_config(OpenH264API::from_source(), cfg).unwrap();
    let mut current = initial as u64;
    let mut last_sent: Option<Instant> = None;
    let mut last_kf: Option<Instant> = None;
    let mut scale = 1usize;
    let mut up_since: Option<Instant> = None;
    for f in rx {
        let est = sh.estimate_bps.load(Relaxed).max(100_000);
        let target = est * 85 / 100;
        if target.abs_diff(current) * 10 > current {
            // max first, so the target never exceeds it
            for (opt, bps) in [(openh264_sys2::ENCODER_OPTION_MAX_BITRATE, target * 2), (openh264_sys2::ENCODER_OPTION_BITRATE, target)] {
                let mut info = openh264_sys2::SBitrateInfo { iLayer: openh264_sys2::SPATIAL_LAYER_ALL, iBitrate: bps as i32 };
                unsafe {
                    enc.raw_api().set_option(opt, (&raw mut info).cast());
                }
            }
            current = target;
            sh.target_bps.store(target, Relaxed);
        }
        let fps = fps_for(est);
        sh.fps.store(fps, Relaxed);
        if let Some(t) = last_sent {
            if f.captured.duration_since(t) < Duration::from_micros(1_000_000 / fps) {
                continue;
            }
        }
        // A keyframe on a slow link can take seconds to arrive. Asking again while one is in
        // flight restarts it and never finishes, so honour at most one request per 3 s.
        if sh.keyframe_wanted.load(Relaxed) && last_kf.is_none_or(|t: Instant| t.elapsed() > Duration::from_secs(3)) {
            sh.keyframe_wanted.store(false, Relaxed);
            enc.force_intra_frame();
            sh.keyframes.fetch_add(1, Relaxed);
            last_kf = Some(Instant::now());
        }
        // Every size change costs a keyframe, so: step down at once, step up only after
        // 5 s with 50% headroom. Without this the ladder oscillates on a 1 Mbit/s link.
        let down = scale_for(est);
        let up = scale_for(est * 2 / 3);
        let mut k = scale;
        if down > scale {
            k = down;
            up_since = None;
        } else if up < scale {
            if up_since.get_or_insert(f.captured).elapsed() > Duration::from_secs(5) {
                k = up;
                up_since = None;
            }
        } else {
            up_since = None;
        }
        if k != scale {
            scale = k; // new size: OpenH264 re-initialises and emits a keyframe itself
            last_kf = Some(Instant::now());
            sh.scale.store(k as u64, Relaxed);
        }
        sh.enc_in.fetch_add(1, Relaxed);
        let t0 = Instant::now();
        let scaled;
        let src = if scale == 1 { &f.yuv } else { scaled = box_downscale(&f.yuv, scale); &scaled };
        let Ok(bits) = enc.encode(src) else { continue };
        let data = bits.to_vec();
        sh.enc_us.fetch_add(t0.elapsed().as_micros() as u64, Relaxed);
        if data.is_empty() {
            continue; // rate control skipped this frame
        }
        last_sent = Some(f.captured);
        sh.enc_out.fetch_add(1, Relaxed);
        sh.enc_bytes.fetch_add(data.len() as u64, Relaxed);
        let rtp = f.captured.duration_since(start).as_micros() as u64 * 9 / 100;
        sh.capture_times.lock().unwrap().insert(rtp, f.captured);
        let _ = out.try_send(Encoded { rtp: MediaTime::from_90khz(rtp), at: f.captured, data });
    }
}

// ---------- peers ----------

fn recv_input<'a>(sock: &UdpSocket, buf: &'a mut [u8], timeout: Duration) -> Option<Input<'a>> {
    sock.set_read_timeout(Some(timeout.max(Duration::from_micros(200)))).unwrap();
    let (n, source) = sock.recv_from(buf).ok()?;
    Some(Input::Receive(
        Instant::now(),
        Receive { proto: Protocol::Udp, source, destination: sock.local_addr().unwrap(), contents: (&buf[..n]).try_into().ok()? },
    ))
}

/// Drive one Rtc until it wants to wait; returns the wake-up deadline.
fn pump(rtc: &mut Rtc, sock: &UdpSocket, mut on_event: impl FnMut(&mut Rtc, Event)) -> Instant {
    loop {
        match rtc.poll_output() {
            Ok(Output::Timeout(t)) => return t,
            Ok(Output::Transmit(t)) => {
                let _ = sock.send_to(&t.contents, t.destination);
            }
            Ok(Output::Event(e)) => on_event(rtc, e),
            Err(e) => panic!("rtc: {e:?}"),
        }
    }
}

fn run_host(mut rtc: Rtc, sock: UdpSocket, mid: Mid, frames: Receiver<Encoded>, sh: Arc<Shared>) {
    let mut buf = vec![0u8; 2000];
    rtc.bwe().set_bitrate(Bitrate::kbps(0), Bitrate::mbps(8)); // no padding beyond the built-in floor: it wastes slow links
    loop {
        let deadline = pump(&mut rtc, &sock, |_, e| match e {
            Event::EgressBitrateEstimate(BweKind::Twcc { estimate, .. }) => sh.estimate_bps.store(estimate.as_u64(), Relaxed),
            Event::KeyframeRequest(_) => sh.keyframe_wanted.store(true, Relaxed),
            _ => {}
        });
        let wait = deadline.saturating_duration_since(Instant::now()).min(Duration::from_millis(1));
        if let Some(input) = recv_input(&sock, &mut buf, wait) {
            rtc.handle_input(input).unwrap();
        }
        loop {
            match frames.try_recv() {
                Ok(f) => {
                    if let Some(w) = rtc.writer(mid) {
                        let pt = w
                            .payload_params()
                            .find(|p| p.spec().codec == Codec::H264 && p.spec().format.packetization_mode == Some(1))
                            .map(|p| p.pt())
                            .expect("negotiated H.264");
                        w.write(pt, f.at, f.rtp, f.data).unwrap();
                    }
                }
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => return,
            }
        }
        rtc.handle_input(Input::Timeout(Instant::now())).unwrap();
    }
}

#[derive(Default)]
struct ViewStats {
    decoded: u64,
    latencies_ms: Vec<f64>,
    last_frame: Option<Instant>,
    freezes: u64,
    decode_errors: u64,
}

fn run_viewer(mut rtc: Rtc, sock: UdpSocket, sh: Arc<Shared>, vs: Arc<Mutex<ViewStats>>) {
    let mut buf = vec![0u8; 2000];
    let mut dec = Decoder::new().unwrap();
    let mut last_kf_req = Instant::now() - Duration::from_secs(10);
    loop {
        let deadline = pump(&mut rtc, &sock, |rtc, e| {
            let Event::MediaData(md) = e else { return };
            let mut want_kf = !md.contiguous;
            match dec.decode(&md.data) {
                Ok(Some(_yuv)) => {
                    let now = Instant::now();
                    let mut v = vs.lock().unwrap();
                    v.decoded += 1;
                    if let Some(t) = sh.capture_times.lock().unwrap().remove(&md.time.rebase(str0m::media::Frequency::NINETY_KHZ).numer()) {
                        v.latencies_ms.push(now.duration_since(t).as_secs_f64() * 1000.0);
                    }
                    if v.last_frame.is_some_and(|l| now.duration_since(l) > Duration::from_millis(500)) {
                        v.freezes += 1;
                    }
                    v.last_frame = Some(now);
                }
                Ok(None) => {}
                Err(_) => {
                    vs.lock().unwrap().decode_errors += 1;
                    want_kf = true;
                }
            }
            if want_kf && last_kf_req.elapsed() > Duration::from_millis(500) {
                if let Some(mut w) = rtc.writer(md.mid) {
                    let _ = w.request_keyframe(None, KeyframeRequestKind::Pli);
                }
                last_kf_req = Instant::now();
            }
        });
        let wait = deadline.saturating_duration_since(Instant::now()).min(Duration::from_millis(5));
        if let Some(input) = recv_input(&sock, &mut buf, wait) {
            rtc.handle_input(input).unwrap();
        }
        rtc.handle_input(Input::Timeout(Instant::now())).unwrap();
    }
}

/// Remove candidates from SDP so the peers can only reach each other through the emulated link.
fn strip_candidates(sdp: String) -> String {
    sdp.lines().filter(|l| !l.starts_with("a=candidate")).map(|l| format!("{l}\r\n")).collect()
}

fn pct(v: &mut [f64], p: f64) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v.sort_by(|a, b| a.total_cmp(b));
    v[((v.len() - 1) as f64 * p).round() as usize]
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let l = link(args.get(1).map_or("slow", |s| s.as_str()));
    let source = args.get(2).map_or("synthetic", |s| s.as_str()).to_string();
    let secs: u64 = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(20);

    str0m::crypto::from_feature_flags().install_process_default();

    let bind = || UdpSocket::bind("127.0.0.1:0").unwrap();
    let (host_sock, view_sock, link_h, link_v) = (bind(), bind(), bind(), bind());
    let (host_addr, view_addr) = (host_sock.local_addr().unwrap(), view_sock.local_addr().unwrap());
    let (link_h_addr, link_v_addr) = (link_h.local_addr().unwrap(), link_v.local_addr().unwrap());

    // host -> link_h ==(emulated)==> link_v -> viewer, and back.
    let down = Arc::new(LinkStats::default());
    let up = Arc::new(LinkStats::default());
    let to_view = Arc::new(Mutex::new(Some(view_addr)));
    let to_host = Arc::new(Mutex::new(Some(host_addr)));
    {
        let (a, b, d) = (link_h.try_clone().unwrap(), link_v.try_clone().unwrap(), down.clone());
        thread::spawn(move || run_link(a, b, to_view, l, d, 0x9E37_79B9_7F4A_7C15));
        let (a, b, u) = (link_v, link_h, up.clone());
        thread::spawn(move || run_link(a, b, to_host, l, u, 0xD1B5_4A32_D192_ED03));
    }

    let now = Instant::now();
    let mut host = Rtc::builder().clear_codecs().enable_h264(true).enable_bwe(Some(Bitrate::kbps(150))).build(now);
    let mut viewer = Rtc::builder().clear_codecs().enable_h264(true).build(now);
    host.add_local_candidate(Candidate::host(host_addr, "udp").unwrap());
    viewer.add_local_candidate(Candidate::host(view_addr, "udp").unwrap());

    let mut api = host.sdp_api();
    let mid = api.add_media(MediaKind::Video, Direction::SendOnly, None, None, None);
    let (offer, pending) = api.apply().unwrap();
    let offer = SdpOffer::from_sdp_string(&strip_candidates(offer.to_sdp_string())).unwrap();
    let answer = viewer.sdp_api().accept_offer(offer).unwrap();
    let answer = SdpAnswer::from_sdp_string(&strip_candidates(answer.to_sdp_string())).unwrap();
    host.sdp_api().accept_answer(pending, answer).unwrap();
    host.add_remote_candidate(Candidate::host(link_h_addr, "udp").unwrap());
    viewer.add_remote_candidate(Candidate::host(link_v_addr, "udp").unwrap());

    let sh = Arc::new(Shared::default());
    let vs = Arc::new(Mutex::new(ViewStats::default()));
    let src_dropped = Arc::new(AtomicU64::new(0));
    let idle = Arc::new(AtomicU64::new(0));
    let (raw_tx, raw_rx) = sync_channel::<RawFrame>(1); // capacity 1: drop frames rather than queue latency
    let (enc_tx, enc_rx) = sync_channel::<Encoded>(4);

    let start = Instant::now();
    {
        let sh = sh.clone();
        thread::spawn(move || run_encoder(raw_rx, enc_tx, sh, start));
    }
    {
        let sh = sh.clone();
        thread::spawn(move || run_host(host, host_sock, mid, enc_rx, sh));
    }
    {
        let (sh, vs) = (sh.clone(), vs.clone());
        thread::spawn(move || run_viewer(viewer, view_sock, sh, vs));
    }
    let _stream = if source == "screen" {
        Some(screen::start(raw_tx, src_dropped.clone(), idle.clone()))
    } else {
        let d = src_dropped.clone();
        thread::spawn(move || synthetic_source(raw_tx, d));
        None
    };

    println!("link={} source={} {}x{} for {}s", l.name, source, W, H, secs);
    println!(" t | est kbit/s | sent kbit/s | fps cap | res  | enc in/out | enc kbit/s | enc ms | fps rx | p50 ms | p95 ms | lost | q-drop | kf");
    let (mut p_in, mut p_out, mut p_eb, mut p_us) = (0, 0, 0, 0);
    let mut prev_bytes = 0;
    let mut prev_decoded = 0;
    let mut all_lat = Vec::new();
    for t in 1..=secs {
        thread::sleep(Duration::from_secs(1));
        let bytes = down.bytes.load(Relaxed);
        let mut v = vs.lock().unwrap();
        let mut lat = std::mem::take(&mut v.latencies_ms);
        all_lat.extend_from_slice(&lat);
        println!(
            "{t:>2} | {:>10} | {:>11} | {:>7} | {:>4} | {:>4}/{:<5} | {:>10} | {:>6} | {:>6} | {:>6.0} | {:>6.0} | {:>4} | {:>6} | {:>2}",
            sh.estimate_bps.load(Relaxed) / 1000,
            (bytes - prev_bytes) * 8 / 1000,
            sh.fps.load(Relaxed),
            H as u64 / sh.scale.load(Relaxed).max(1),
            sh.enc_in.load(Relaxed) - p_in,
            sh.enc_out.load(Relaxed) - p_out,
            (sh.enc_bytes.load(Relaxed) - p_eb) * 8 / 1000,
            (sh.enc_us.load(Relaxed) - p_us) / 1000 / (sh.enc_in.load(Relaxed) - p_in).max(1),
            v.decoded - prev_decoded,
            pct(&mut lat, 0.5),
            pct(&mut lat, 0.95),
            down.lost.load(Relaxed),
            down.overflow.load(Relaxed),
            sh.keyframes.load(Relaxed),
        );
        prev_bytes = bytes;
        (p_in, p_out, p_eb, p_us) = (sh.enc_in.load(Relaxed), sh.enc_out.load(Relaxed), sh.enc_bytes.load(Relaxed), sh.enc_us.load(Relaxed));
        prev_decoded = v.decoded;
    }
    let v = vs.lock().unwrap();
    let total_bytes = down.bytes.load(Relaxed);
    println!("--- summary ({}, {})", l.name, source);
    println!("decoded frames: {} ({:.1} fps avg)", v.decoded, v.decoded as f64 / secs as f64);
    println!(
        "latency capture->decoded: p50 {:.0} ms, p95 {:.0} ms, max {:.0} ms (link one-way delay {} ms)",
        pct(&mut all_lat, 0.5),
        pct(&mut all_lat, 0.95),
        pct(&mut all_lat, 1.0),
        l.one_way.as_millis()
    );
    println!("avg downstream: {} kbit/s, upstream: {} kbit/s", total_bytes * 8 / 1000 / secs, up.bytes.load(Relaxed) * 8 / 1000 / secs);
    println!(
        "freezes >500ms: {}, decode errors: {}, keyframes forced: {}, source frames dropped (encoder busy): {}, idle screen frames skipped: {}",
        v.freezes,
        v.decode_errors,
        sh.keyframes.load(Relaxed),
        src_dropped.load(Relaxed),
        idle.load(Relaxed)
    );
    std::process::exit(0);
}
