# Spike 1: streaming pipeline on macOS

Throwaway Phase 0 code. It answers one question: can screen capture, H.264 encoding and WebRTC transport, built only from permissively licensed parts, give usable remote desktop video on slow links?

```
ScreenCaptureKit (NV12) -> OpenH264 -> str0m (WebRTC) -> link emulator -> str0m -> OpenH264 decode
```

Both peers run in one process over loopback UDP, so one clock measures the delay from capture to decoded frame exactly. A built-in link emulator sits between them (bandwidth cap, one-way delay, random loss, drop-tail queue). Drawing the frame on screen is not included, so add one display refresh (about 8 to 17 ms) to every delay figure.

All dependencies are permissively licensed: str0m (MIT or Apache-2.0), openh264 crate (BSD-2-Clause, builds Cisco's OpenH264 from source), screencapturekit (MIT or Apache-2.0).

## Running it

```
cargo build --release
./target/release/stream-spike <lan|broadband|slow|very-slow> <synthetic|screen> <seconds>
```

`screen` needs the Screen Recording permission for the terminal app. `synthetic` generates a 1080p page of text-like blocks scrolling 4 pixels per frame, which is a hard case (every frame changes) and repeatable.

| Profile | Bandwidth | One-way delay | Random loss | Queue |
|---|---|---|---|---|
| lan | unlimited | 1 ms | 0% | 50 ms |
| broadband | 5 Mbit/s | 15 ms | 0.1% | 100 ms |
| slow | 1 Mbit/s | 40 ms | 0.5% | 200 ms |
| very-slow | 256 kbit/s | 150 ms | 1% | 400 ms |

The link emulator and these profiles now live in the shared library [`tools/netem`](../../tools/netem/src/lib.rs).

Raw output of every run is in `results/`.

## Results

Machine: 2019 MacBook Pro, Intel Core i9-9880H, macOS 26.5. Software encoding only. Final version of the code, 40 second runs (synthetic) and 20 second runs (screen).

| Link | Source | Frames per second | Median delay | 95th percentile delay | Average bitrate | Freezes over 500 ms |
|---|---|---|---|---|---|---|
| lan | synthetic scroll | 26.6 | 17 ms | 21 ms | 1,033 kbit/s | 0 |
| broadband | synthetic scroll | 24.3 | 36 ms | 45 ms | 668 kbit/s | 0 |
| slow | synthetic scroll | 7.6 | 70 ms | 429 ms | 259 kbit/s | 3 |
| very-slow | synthetic scroll | 4.2 | 173 ms | 1,582 ms | 108 kbit/s | 5 |
| lan | real screen | 11.7 | 25 ms | 40 ms | 237 kbit/s | 0 |
| slow | real screen | 6.3 | 60 ms | 1,286 ms | 143 kbit/s | 2 |
| very-slow | real screen | 4.3 | 172 ms | 868 ms | 113 kbit/s | 2 |

The real screen was mostly static during the runs, so its frame rate counts only frames that changed. The best slow-link result came from an earlier setting (more padding traffic, higher starting estimate): steady 540p at 12.8 fps with a 68 ms median delay. See `results/slow-synthetic-v2.txt`.

## Findings

1. The pipeline works with permissive parts only. str0m, OpenH264 and ScreenCaptureKit fitted together in one Rust program without C++ build pain. The only system requirement was CMake for the crypto library.

2. On good links, encoding dominates the delay. Software H.264 at 1080p takes 12 to 13 ms per frame on this CPU. With a 15 ms one-way link the median delay was 36 ms. A hardware encoder (VideoToolbox, NVENC and others) should cut the encoding share.

3. Capture YUV, never RGB. Converting BGRA to YUV on the CPU added about 36 ms per 1080p frame (median 61 ms against 25 ms after switching ScreenCaptureKit to NV12 output, which the GPU produces).

4. Idle detection comes free. ScreenCaptureKit marks unchanged frames as idle. Skipping them brought a static desktop down to about 5 kbit/s of video.

5. Keyframes are the main danger on slow links. A 1080p keyframe of text was about 1 Mbit. On the 256 kbit/s link that takes around 4 seconds, the queue overflows, the frame arrives broken, the viewer asks for another keyframe, and the cycle never ends. The first version decoded zero frames on that link. Three changes fixed it: a resolution ladder (1080p, 540p, 360p by estimated bandwidth), honouring at most one keyframe request every 3 seconds, and starting at low resolution.

6. Each resolution change costs a keyframe, so the ladder needs hysteresis. Without it the 1 Mbit/s link flipped between 540p and 360p. The final code steps down at once and steps up only after 5 seconds with 50% spare bandwidth.

7. str0m's bandwidth estimate is unstable with screen traffic. Screen video is often far below the link capacity, so the estimator has little to measure. On the 1 Mbit/s link it drifted down to 100 to 300 kbit/s. Keeping 100 kbit/s of padding held the estimate up (finding above, the v2 run), but padding wastes capacity a 256 kbit/s link cannot spare. Remote desktop needs rate control designed for this traffic pattern, and this is the main point for the libwebrtc comparison.

8. Random loss of 0.5% to 1% was repaired by retransmission without decode errors whenever the link was not overloaded. The decode errors seen happened only after queue overflow.

## What this spike does not show

- Display and input round trip (time from a mouse move to the change appearing on the controller's screen).
- Hardware encoding, intra refresh, or long-term reference frames instead of keyframes.
- Real networks, NAT traversal or TURN relays. Loopback with an emulator is cleaner than the internet.
- Windows. The same test on DXGI capture and Media Foundation encoding needs a Windows machine.
- libwebrtc. Its bandwidth estimation and screen-sharing mode are more mature and need the same test.

## Next steps

1. Spike 1b: run the same emulator and workloads through libwebrtc and compare startup time, estimate stability and freezes on the slow and very-slow profiles. This decides str0m against libwebrtc.
2. Replace OpenH264 with the VideoToolbox hardware encoder and test intra refresh, so slow links never need full keyframes after the start.
3. Send the first frame small (low resolution or high quantiser) and refine it, so a session starts in under a second on 256 kbit/s.
4. Add a Metal renderer and measure the full input-to-display delay.
5. Port the host side to Windows (DXGI Desktop Duplication, Media Foundation) once a Windows machine or VM is available.
