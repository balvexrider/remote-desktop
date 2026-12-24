//! Tests of the relay with real UDP packets over loopback.

use std::io::{self, ErrorKind};
use std::net::UdpSocket;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

use netem::{Counters, Link, Shaper, relay};

/// How long a test waits for something that should happen at once.
const PATIENCE: Duration = Duration::from_secs(10);

const FAST: Link = Link {
    bits_per_second: None,
    one_way_delay: Duration::ZERO,
    loss: 0.0,
    queue_limit: Duration::ZERO,
};

fn socket() -> UdpSocket {
    let socket = UdpSocket::bind("127.0.0.1:0").expect("bind to loopback");
    socket
        .set_read_timeout(Some(PATIENCE))
        .expect("set timeout");
    socket
}

/// A sender, the relay's two sockets and a receiver, all on loopback.
struct Path {
    sender: UdpSocket,
    input: UdpSocket,
    output: UdpSocket,
    receiver: UdpSocket,
    counters: Counters,
}

impl Path {
    fn new() -> Self {
        let (sender, input) = (socket(), socket());
        sender
            .connect(input.local_addr().expect("address"))
            .expect("connect");
        Self {
            sender,
            input,
            output: socket(),
            receiver: socket(),
            counters: Counters::default(),
        }
    }

    /// Runs the relay while `test` runs, stops it and returns what the relay returned. Fails
    /// if the relay does not end in time.
    fn run(&self, link: Link, test: impl FnOnce()) -> io::Result<()> {
        /// Stops the relay even if the test fails, so that the scope can end.
        struct StopOnDrop<'a>(&'a AtomicBool);
        impl Drop for StopOnDrop<'_> {
            fn drop(&mut self) {
                self.0.store(true, Relaxed);
            }
        }

        let stop = AtomicBool::new(false);
        let to = self.receiver.local_addr().expect("address");
        let shaper = Shaper::new(link, 1 << 40, Instant::now()).expect("valid link");
        let (done, result) = mpsc::channel();
        thread::scope(|s| {
            let stopper = StopOnDrop(&stop);
            s.spawn(|| {
                let ended = relay(&self.input, &self.output, to, shaper, &self.counters, &stop);
                let _ = done.send(ended);
            });
            test();
            drop(stopper);
            result.recv_timeout(PATIENCE).expect("the relay ended")
        })
    }

    fn receive(&self) -> Vec<u8> {
        let mut buf = vec![0; 65_535];
        let n = self.receiver.recv(&mut buf).expect("a packet arrived");
        buf.truncate(n);
        buf
    }

    fn assert_nothing_arrived(&self) {
        self.receiver.set_nonblocking(true).expect("nonblocking");
        let got = self.receiver.recv(&mut [0; 1]).map_err(|e| e.kind());
        assert_eq!(got, Err(ErrorKind::WouldBlock));
    }

    fn counted(&self) -> [u64; 3] {
        let c = &self.counters;
        [&c.bytes, &c.lost, &c.overflow].map(|n| n.load(Relaxed))
    }
}

fn wait_for(counter: &AtomicU64, value: u64) {
    let deadline = Instant::now() + PATIENCE;
    while counter.load(Relaxed) < value {
        assert!(Instant::now() < deadline, "counter stayed below {value}");
        thread::sleep(Duration::from_millis(1));
    }
}

#[test]
fn packets_arrive_unchanged_in_order_and_not_before_the_delay() {
    let path = Path::new();
    let link = Link {
        one_way_delay: Duration::from_millis(30),
        ..FAST
    };
    let packets = [&b"first"[..], &[], &[0, 255, 7]];
    path.run(link, || {
        let sent = Instant::now();
        for packet in packets {
            path.sender.send(packet).expect("send");
        }
        assert_eq!(path.receive(), packets[0]);
        assert!(sent.elapsed() >= link.one_way_delay, "{:?}", sent.elapsed());
        assert_eq!(path.receive(), packets[1]);
        assert_eq!(path.receive(), packets[2]);
    })
    .expect("clean stop");
    assert_eq!(path.counted(), [8, 0, 0]);
}

#[test]
fn large_packets_are_not_cut() {
    let path = Path::new();
    // macOS sends no more than 9216 bytes by default.
    let packet: Vec<u8> = (0..9000).map(|i| (i % 251) as u8).collect();
    path.run(FAST, || {
        path.sender.send(&packet).expect("send");
        assert!(path.receive() == packet, "the packet changed on the way");
    })
    .expect("clean stop");
    assert_eq!(path.counted(), [9000, 0, 0]);
}

#[test]
fn lost_packets_are_counted_and_never_arrive() {
    let path = Path::new();
    let link = Link { loss: 1.0, ..FAST };
    path.run(link, || {
        for _ in 0..3 {
            path.sender.send(b"lost").expect("send");
        }
        wait_for(&path.counters.lost, 3);
    })
    .expect("clean stop");
    path.assert_nothing_arrived();
    assert_eq!(path.counted(), [0, 3, 0]);
}

/// At 1 bit/s the first packet keeps the link busy for minutes, so the others find the queue
/// full, and stopping has to abandon it.
#[test]
fn overflows_are_counted_and_stopping_abandons_packets_on_the_way() {
    let path = Path::new();
    let link = Link {
        bits_per_second: Some(1),
        ..FAST
    };
    path.run(link, || {
        for _ in 0..3 {
            path.sender.send(b"slow").expect("send");
        }
        wait_for(&path.counters.overflow, 2);
    })
    .expect("clean stop");
    path.assert_nothing_arrived();
    assert_eq!(path.counted(), [4, 0, 2]);
}

/// Without this the relay would ask an empty socket for packets as fast as it can.
#[test]
fn nonblocking_input_is_made_blocking() {
    let path = Path::new();
    path.input.set_nonblocking(true).expect("nonblocking");
    path.run(FAST, || {
        path.sender.send(b"packet").expect("send");
        assert_eq!(path.receive(), b"packet");
    })
    .expect("clean stop");
    path.input
        .set_read_timeout(Some(Duration::from_millis(50)))
        .expect("set timeout");
    let asked = Instant::now();
    path.input.recv(&mut [0; 1]).expect_err("no packet");
    assert!(
        asked.elapsed() >= Duration::from_millis(40),
        "it did not wait"
    );
}

/// A TCP listener takes a read timeout like a UDP socket, but receiving from it always fails.
#[cfg(unix)]
#[test]
fn broken_input_ends_the_relay_with_the_error() {
    use std::os::fd::OwnedFd;

    let mut path = Path::new();
    let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("bind to loopback");
    path.input = UdpSocket::from(OwnedFd::from(listener));
    let (ended, wait) = mpsc::channel();
    thread::spawn(move || {
        let to = path.receiver.local_addr().expect("address");
        let shaper = Shaper::new(FAST, 1, Instant::now()).expect("valid link");
        let never = AtomicBool::new(false);
        let result = relay(
            &path.input,
            &path.output,
            to,
            shaper,
            &path.counters,
            &never,
        );
        let _ = ended.send(result);
    });
    let result = wait
        .recv_timeout(PATIENCE)
        .expect("the relay ended by itself");
    assert_eq!(result.map_err(|e| e.kind()), Err(ErrorKind::NotConnected));
}

/// A packet that nobody receives makes the next receive on the same socket fail once.
#[cfg(unix)]
#[test]
fn refused_packet_does_not_end_the_relay() {
    let mut path = Path::new();
    // Close the sender's socket, send to it, and open it again on the same port. If something
    // else has taken the port meanwhile, start again with another one.
    path.sender = loop {
        let sender = socket();
        let address = sender.local_addr().expect("address");
        path.input = socket();
        path.input.connect(address).expect("connect");
        drop(sender);
        path.input.send(b"nobody is there").expect("send");
        if let Ok(sender) = UdpSocket::bind(address) {
            break sender;
        }
    };
    path.sender
        .connect(path.input.local_addr().expect("address"))
        .expect("connect");
    path.run(FAST, || {
        path.sender.send(b"packet").expect("send");
        assert_eq!(path.receive(), b"packet");
    })
    .expect("clean stop");
}
