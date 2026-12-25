use std::io::{self, ErrorKind};
use std::net::{SocketAddr, UdpSocket};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::mpsc::{Receiver, sync_channel};
use std::thread;
use std::time::{Duration, Instant};

use crate::{Decision, Shaper};

/// Room for the largest UDP payload over IPv4 (65,507 bytes) or IPv6 (65,527 bytes), so no
/// packet is cut.
const BUFFER_BYTES: usize = u16::MAX as usize;

/// Most packets on the way at once.
const MAX_IN_FLIGHT: usize = 100_000;

/// How often a waiting thread checks whether it should stop.
const STOP_CHECK: Duration = Duration::from_millis(100);

/// What a [`relay`] has done so far. Other threads may read it while the relay runs.
///
/// The packets that a relay has read are `accepted` plus `lost` plus `overflow`. Any others that
/// were sent to it are still unread in the buffer of `input`, or the operating system dropped
/// them. An accepted packet is sent, counted in `failed`, still on the way, or abandoned because
/// the relay was stopped.
#[derive(Debug, Default)]
pub struct Counters {
    /// Packets accepted by the link.
    pub accepted: AtomicU64,
    /// Payload bytes of the accepted packets, without headers.
    pub bytes: AtomicU64,
    /// Packets lost at random.
    pub lost: AtomicU64,
    /// Packets dropped because of the queue limit.
    pub overflow: AtomicU64,
    /// Packets that the link delivered but the output socket could not send. In a working setup
    /// this stays 0.
    pub failed: AtomicU64,
    /// The greatest lateness of a sent packet: how long after its release time it was sent, in
    /// microseconds. Time that a packet waits before the relay reads it is not included.
    ///
    /// A benchmark should reject a run in which this is too high. Sustained overload shows as
    /// hundreds of milliseconds or more, and one stall of the machine can give tens. A benchmark
    /// should also check that no packets are missing and look at its own delay percentiles.
    pub max_late_micros: AtomicU64,
}

/// Moves packets that arrive on `input` through the shaper, and sends them from `output` to `to`.
///
/// This is one direction of a link. Run a second relay with its own shaper for the other
/// direction. The two may share a pair of sockets through [`UdpSocket::try_clone`].
///
/// The call blocks until `stop` is true, which it notices within about 200 ms. Packets still on
/// the way are then abandoned.
///
/// A test that joins the relay, for example with [`thread::scope`], hangs if an assertion fails
/// before `stop` is set. Set `stop` from a drop guard, or wait for the relay with a time limit.
///
/// # Limits
///
/// - Packets of any size are received whole. The largest UDP payload is 65,507 bytes over IPv4
///   and 65,527 bytes over IPv6.
/// - macOS refuses to send more than 9216 bytes from a socket with the default send buffer. To
///   relay larger packets there, raise `SO_SNDBUF` on `output` first, and on the socket the
///   packets come from. The standard library has no function for it.
/// - Packets leave at their release time or later, never earlier. On macOS they leave up to about
///   0.5 ms late on the `lan` profile and 5 to 10 ms late on the slower ones. This varies from
///   packet to packet, with rare outliers of tens of milliseconds.
/// - The packet rate is finite. On a 2019 MacBook Pro (Core i9), packets of 1200 bytes on `lan`
///   were fine at 50,000 a second and piled up at 140,000. A throttled or busy machine reaches its
///   limit much earlier. Beyond the limit the delay grows, which
///   [`Counters::max_late_micros`] shows.
/// - Up to 100,000 packets can be on the way. Beyond that the relay stops reading `input` until
///   one leaves, and the operating system drops what does not fit in the socket's buffer.
/// - Packets on the way are held in memory, which is about 160 MB for 100,000 packets of 1200
///   bytes. Larger packets need more in proportion, up to about 6.5 GB for 100,000 of the largest
///   (calculated). When a benchmark measures CPU or memory, run the relay in a separate process.
/// - `output` must not be connected, and must be of the same address family as `to`. A packet
///   that it cannot send is dropped and counted in [`Counters::failed`].
/// - Packets are accepted from any sender and leave with the address of `output`. Bind `input` to
///   loopback, or anyone who can reach it can send to `to`.
/// - Packets sent while no relay runs wait in the socket's buffer, and the next relay delivers
///   them. Stopping a relay is therefore not an outage.
/// - `input` is switched to blocking mode and its read timeout is changed. This also affects its
///   clones, so nothing else should receive from it.
///
/// # Errors
///
/// Returns the error if `input` cannot be set up or fails for good, or if a thread cannot be
/// started. Packets already on the way are still delivered first, unless `stop` is set. That can
/// take as long as the link needs, which can be hours or days on an extremely slow link.
pub fn relay(
    input: &UdpSocket,
    output: &UdpSocket,
    to: SocketAddr,
    mut shaper: Shaper,
    counters: &Counters,
    stop: &AtomicBool,
) -> io::Result<()> {
    input.set_nonblocking(false)?;
    input.set_read_timeout(Some(STOP_CHECK))?;
    thread::scope(|scope| {
        // The sending end is dropped when this closure ends, which ends the other thread too.
        let (packets_in, packets_out) = sync_channel(MAX_IN_FLIGHT);
        thread::Builder::new()
            .spawn_scoped(scope, || deliver(packets_out, output, to, counters, stop))?;
        let mut buf = vec![0; BUFFER_BYTES];
        while !stop.load(Relaxed) {
            let len = match input.recv_from(&mut buf) {
                Ok((len, _)) => len,
                Err(e) if is_temporary(e.kind()) => continue,
                Err(e) => return Err(e),
            };
            let now = Instant::now();
            // The buffer is no longer than u16::MAX, so the length always fits.
            let payload_len = u16::try_from(len).unwrap_or(u16::MAX);
            match shaper.decide(payload_len, now) {
                Decision::Lost => {
                    counters.lost.fetch_add(1, Relaxed);
                }
                Decision::Overflow => {
                    counters.overflow.fetch_add(1, Relaxed);
                }
                Decision::Release(release) => {
                    counters.accepted.fetch_add(1, Relaxed);
                    counters.bytes.fetch_add(u64::from(payload_len), Relaxed);
                    // This fails only once the other thread has stopped, and then so does this one.
                    let _ = packets_in.send((release, buf[..len].to_vec()));
                }
            }
        }
        Ok(())
    })
}

/// Sends each packet at its release time. The model never reorders, so they come in order.
fn deliver(
    packets_out: Receiver<(Instant, Vec<u8>)>,
    output: &UdpSocket,
    to: SocketAddr,
    counters: &Counters,
    stop: &AtomicBool,
) {
    for (release, packet) in packets_out {
        let late = loop {
            if stop.load(Relaxed) {
                return;
            }
            let now = Instant::now();
            if now >= release {
                break now - release;
            }
            thread::sleep((release - now).min(STOP_CHECK));
        };
        if output.send_to(&packet, to).is_ok() {
            let micros = u64::try_from(late.as_micros()).unwrap_or(u64::MAX);
            counters.max_late_micros.fetch_max(micros, Relaxed);
        } else {
            counters.failed.fetch_add(1, Relaxed);
        }
    }
}

/// Whether receiving can work again after this error. The first three only mean that nothing
/// arrived in time. The others report that an earlier outgoing packet was refused or could not
/// reach its destination, and each report is given once.
fn is_temporary(kind: ErrorKind) -> bool {
    matches!(
        kind,
        ErrorKind::WouldBlock
            | ErrorKind::TimedOut
            | ErrorKind::Interrupted
            | ErrorKind::ConnectionRefused
            | ErrorKind::ConnectionReset
            | ErrorKind::HostUnreachable
            | ErrorKind::NetworkUnreachable
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reports_about_earlier_packets_are_temporary() {
        for kind in [
            ErrorKind::ConnectionRefused,
            ErrorKind::ConnectionReset,
            ErrorKind::HostUnreachable,
            ErrorKind::NetworkUnreachable,
        ] {
            assert!(is_temporary(kind), "{kind:?}");
        }
    }

    #[test]
    fn the_greatest_lateness_is_kept() {
        let output = UdpSocket::bind("127.0.0.1:0").expect("bind to loopback");
        let to = output.local_addr().expect("address");
        let now = Instant::now();
        let very_late = now - Duration::from_millis(50);
        let (packets_in, packets_out) = sync_channel(2);
        for release in [very_late, now] {
            packets_in.send((release, vec![0])).expect("send");
        }
        drop(packets_in);
        let counters = Counters::default();
        deliver(packets_out, &output, to, &counters, &AtomicBool::new(false));
        let late = counters.max_late_micros.load(Relaxed);
        let most = very_late.elapsed().as_micros() as u64;
        assert!(
            (50_000..=most).contains(&late),
            "{late} not in 50000..={most}"
        );
    }
}
