//! Tests of the relay with real UDP packets over loopback.

use std::io::{self, ErrorKind};
use std::net::{SocketAddr, UdpSocket};
use std::sync::Arc;
#[cfg(unix)]
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::mpsc::{self, Receiver};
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

/// Stops the relay, also when a test fails.
struct StopOnDrop(Arc<AtomicBool>);

impl Drop for StopOnDrop {
    fn drop(&mut self) {
        self.0.store(true, Relaxed);
    }
}

/// A sender, the relay's two sockets and a receiver, all on loopback.
struct Path {
    sender: UdpSocket,
    input: UdpSocket,
    output: UdpSocket,
    receiver: UdpSocket,
    /// Where the relay sends to: the receiver, unless a test changes it.
    to: SocketAddr,
    counters: Arc<Counters>,
}

impl Path {
    fn new() -> Self {
        let (sender, input, receiver) = (socket(), socket(), socket());
        sender
            .connect(input.local_addr().expect("address"))
            .expect("connect");
        Self {
            sender,
            input,
            output: socket(),
            to: receiver.local_addr().expect("address"),
            receiver,
            counters: Arc::default(),
        }
    }

    /// Starts the relay in its own thread. Returns its stop flag and, once it ends, its result.
    ///
    /// Nothing waits for the thread itself, so a relay that never ends fails its test instead of
    /// hanging it.
    fn start(&self, link: Link) -> (StopOnDrop, Receiver<io::Result<()>>) {
        let input = self.input.try_clone().expect("clone");
        let output = self.output.try_clone().expect("clone");
        let to = self.to;
        let shaper = Shaper::new(link, 1 << 40, Instant::now()).expect("valid link");
        let counters = self.counters.clone();
        let stop = Arc::new(AtomicBool::new(false));
        let stopper = StopOnDrop(stop.clone());
        let (done, ended) = mpsc::channel();
        thread::spawn(move || {
            let _ = done.send(relay(&input, &output, to, shaper, &counters, &stop));
        });
        (stopper, ended)
    }

    /// Runs the relay while `test` runs, stops it and returns what the relay returned.
    fn run(&self, link: Link, test: impl FnOnce()) -> io::Result<()> {
        let (stopper, ended) = self.start(link);
        test();
        drop(stopper);
        ended.recv_timeout(PATIENCE).expect("the relay ended")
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

    fn counted(&self) -> [u64; 4] {
        let c = &self.counters;
        [&c.bytes, &c.lost, &c.overflow, &c.failed].map(|n| n.load(Relaxed))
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
    assert_eq!(path.counted(), [8, 0, 0, 0]);
}

/// Held while a process starts and while a port has to stay closed. A process that is starting
/// briefly has copies of all open sockets, so a socket closed at that moment keeps its port.
#[cfg(unix)]
static NO_NEW_PROCESSES: Mutex<()> = Mutex::new(());

/// Lets a socket send packets of any size. macOS refuses more than 9216 bytes until the send
/// buffer is larger, and the standard library cannot change that, so the system's own Perl does
/// it on the socket it is given as standard input.
///
/// shortcut: needs `/usr/bin/perl`, use a development dependency if macOS stops including it
#[cfg(target_os = "macos")]
fn allow_large_packets(socket: &UdpSocket) {
    use std::os::fd::OwnedFd;
    use std::process::{Command, Stdio};

    let shared = OwnedFd::from(socket.try_clone().expect("clone"));
    let _guard = NO_NEW_PROCESSES.lock();
    let status = Command::new("/usr/bin/perl")
        .args(["-MSocket", "-e"])
        .arg("setsockopt(STDIN, SOL_SOCKET, SO_SNDBUF, 1 << 18) or die $!")
        .stdin(Stdio::from(shared))
        .status()
        .expect("run perl");
    assert!(status.success(), "set the send buffer: {status}");
}

/// Other systems send packets of any size from the start.
#[cfg(not(target_os = "macos"))]
fn allow_large_packets(_: &UdpSocket) {}

#[test]
fn largest_ipv4_packet_is_not_cut() {
    let path = Path::new();
    allow_large_packets(&path.sender);
    allow_large_packets(&path.output);
    let packet: Vec<u8> = (0..65_507).map(|i| (i % 251) as u8).collect();
    path.run(FAST, || {
        path.sender.send(&packet).expect("send");
        assert!(path.receive() == packet, "the packet changed on the way");
    })
    .expect("clean stop");
    assert_eq!(path.counted(), [65_507, 0, 0, 0]);
}

/// The output is an IPv4 socket, so it cannot send to an IPv6 address.
#[test]
fn packets_that_cannot_be_sent_are_counted() {
    let mut path = Path::new();
    path.to = "[::1]:9".parse().expect("address");
    path.run(FAST, || {
        for _ in 0..3 {
            path.sender.send(b"packet").expect("send");
        }
        wait_for(&path.counters.failed, 3);
    })
    .expect("clean stop");
    assert_eq!(path.counted(), [18, 0, 0, 3]);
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
    assert_eq!(path.counted(), [0, 3, 0, 0]);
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
    assert_eq!(path.counted(), [4, 0, 2, 0]);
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
    let (_stopper, ended) = path.start(FAST);
    let result = ended
        .recv_timeout(PATIENCE)
        .expect("the relay ended by itself");
    assert_eq!(result.map_err(|e| e.kind()), Err(ErrorKind::NotConnected));
}

/// A packet that nobody receives makes the next receive on the same socket fail once.
#[cfg(unix)]
#[test]
fn refused_packet_does_not_end_the_relay() {
    let mut path = Path::new();
    (path.sender, path.input) = (0..10)
        .find_map(|_| sender_and_input_with_a_refused_packet())
        .expect("a refused packet");
    path.run(FAST, || {
        path.sender.send(b"packet").expect("send");
        assert_eq!(path.receive(), b"packet");
    })
    .expect("clean stop");
}

/// Returns `None` if something else took the sender's port while it was closed.
///
/// The refusal comes back shortly after the packet is sent, and only while the port is closed.
/// Asking the input socket for it would use it up. So a second socket sends to the same port
/// afterwards, and once that one is refused, the input socket's refusal has come back too.
#[cfg(unix)]
fn sender_and_input_with_a_refused_packet() -> Option<(UdpSocket, UdpSocket)> {
    let _guard = NO_NEW_PROCESSES.lock();
    let (sender, input, witness) = (socket(), socket(), socket());
    let address = sender.local_addr().expect("address");
    input.connect(address).expect("connect");
    witness.connect(address).expect("connect");
    drop(sender);
    input.send(b"nobody is there").expect("send");
    witness.send(b"nobody is there").expect("send");
    let refused = witness.recv(&mut [0; 1]).map_err(|e| e.kind());
    if refused != Err(ErrorKind::ConnectionRefused) {
        return None;
    }
    let sender = UdpSocket::bind(address).ok()?;
    let to = input.local_addr().expect("address");
    sender.connect(to).expect("connect");
    Some((sender, input))
}
