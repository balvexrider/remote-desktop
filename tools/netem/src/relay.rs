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
#[derive(Debug, Default)]
pub struct Counters {
    /// Payload bytes of the packets accepted by the link, without headers. Packets that are still
    /// on the way, are abandoned or fail to be sent are included.
    pub bytes: AtomicU64,
    /// Packets lost at random.
    pub lost: AtomicU64,
    /// Packets dropped because of the queue limit.
    pub overflow: AtomicU64,
    /// Packets that the link delivered but the output socket could not send. In a working setup
    /// this stays 0.
    pub failed: AtomicU64,
}

/// Moves packets that arrive on `input` through the shaper, and sends them from `output` to `to`.
///
/// This is one direction of a link. Run a second relay with its own shaper for the other
/// direction. The two may share a pair of sockets through [`UdpSocket::try_clone`].
///
/// The call blocks until `stop` is true, which it notices within about 200 ms. Packets still on
/// the way are then abandoned.
///
/// # Limits
///
/// - Packets of any size are received whole. The largest UDP payload is 65,507 bytes over IPv4
///   and 65,527 bytes over IPv6.
/// - macOS refuses to send more than 9216 bytes from a socket with the default send buffer. To
///   relay larger packets there, raise `SO_SNDBUF` on `output` first, and on the socket the
///   packets come from. The standard library has no function for it.
/// - Packets leave at their release time or later, never earlier. How much later depends on the
///   operating system's timers and load.
/// - Up to 100,000 packets can be on the way. Beyond that the relay stops reading `input` until
///   one leaves, and the operating system drops what does not fit in the socket's buffer.
/// - `output` must not be connected, and must be of the same address family as `to`. A packet
///   that it cannot send is dropped and counted in [`Counters::failed`].
/// - Packets are accepted from any sender.
/// - `input` is switched to blocking mode and its read timeout is changed. This also affects its
///   clones, so nothing else should receive from it.
///
/// # Errors
///
/// Returns the error if `input` cannot be set up or fails for good, or if a thread cannot be
/// started. Packets already on the way are still delivered first, unless `stop` is set.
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
    let (on_the_way, arrivals) = sync_channel(MAX_IN_FLIGHT);
    thread::scope(|scope| {
        thread::Builder::new()
            .spawn_scoped(scope, || deliver(arrivals, output, to, counters, stop))?;
        // Dropped when this closure ends, which ends the other thread too.
        let on_the_way = on_the_way;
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
                    counters.bytes.fetch_add(u64::from(payload_len), Relaxed);
                    // This fails only once the other thread has stopped, and then so does this one.
                    let _ = on_the_way.send((release, buf[..len].to_vec()));
                }
            }
        }
        Ok(())
    })
}

/// Sends each packet at its release time. The model never reorders, so they come in order.
fn deliver(
    arrivals: Receiver<(Instant, Vec<u8>)>,
    output: &UdpSocket,
    to: SocketAddr,
    counters: &Counters,
    stop: &AtomicBool,
) {
    for (release, packet) in arrivals {
        loop {
            if stop.load(Relaxed) {
                return;
            }
            let wait = release.saturating_duration_since(Instant::now());
            if wait.is_zero() {
                break;
            }
            thread::sleep(wait.min(STOP_CHECK));
        }
        if output.send_to(&packet, to).is_err() {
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
}
