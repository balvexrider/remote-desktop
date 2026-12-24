//! An emulator of one direction of a slow or lossy network link, for tests.
//!
//! [`Shaper`] decides what happens to each packet. It has no sockets and no clock: the caller
//! passes the time in, so tests of it are exact and never sleep. [`relay`] runs real UDP packets
//! through a shaper.
//!
//! # The model
//!
//! 1. A packet is lost at random, at the configured rate, before it reaches the queue.
//! 2. A packet that finds the link busy waits its turn. If it would wait longer than the queue
//!    limit, it is dropped (a drop-tail queue).
//! 3. Sending takes the size of the packet divided by the bandwidth. Every packet counts 28
//!    bytes more than its payload, for the IPv4 and UDP headers.
//! 4. The packet arrives after the one-way delay.
//!
//! Lost and dropped packets use no bandwidth.
//!
//! # Limits
//!
//! - There is no jitter, reordering, duplication or corruption, and the bandwidth does not
//!   change over time.
//! - Losses are independent of each other. Real links often lose packets in bursts.
//! - Headers are those of IPv4 without options. IPv6 headers and link layer framing are not
//!   counted, and neither is IP fragmentation: a large packet is sent or lost as a whole.
//! - The queue is limited by waiting time, not by bytes or packets.
//! - A link with unlimited bandwidth never queues, so its queue limit has no effect.

#![forbid(unsafe_code)]
#![warn(missing_docs)]

mod relay;

use std::fmt;
use std::time::{Duration, Instant};

pub use relay::{Counters, relay};

/// The settings of one direction of a link. [`Shaper::new`] checks them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Link {
    /// Bandwidth in bits per second, or `None` for no limit. It must not be 0.
    pub bits_per_second: Option<u64>,
    /// Time from the end of sending to arrival, at most [`Link::MAX_ONE_WAY_DELAY`].
    pub one_way_delay: Duration,
    /// Share of packets lost at random, from 0 (none) to 1 (all).
    pub loss: f64,
    /// Longest time a packet may wait for the link to be free. A packet that would wait
    /// exactly this long is still sent.
    pub queue_limit: Duration,
}

impl Link {
    /// The longest one-way delay a link may have, far above any real one.
    pub const MAX_ONE_WAY_DELAY: Duration = Duration::from_secs(60);

    /// The link profile with this name, or `None` if there is no such profile.
    ///
    /// | Name | Bandwidth | One-way delay | Loss | Queue limit |
    /// |---|---|---|---|---|
    /// | `lan` | unlimited | 1 ms | 0% | 50 ms |
    /// | `broadband` | 5 Mbit/s | 15 ms | 0.1% | 100 ms |
    /// | `slow` | 1 Mbit/s | 40 ms | 0.5% | 200 ms |
    /// | `very-slow` | 256 kbit/s | 150 ms | 1% | 400 ms |
    ///
    /// The feasibility study's streaming measurements used these values, so a change to them
    /// makes later results impossible to compare with it.
    pub fn profile(name: &str) -> Option<Self> {
        let (bits_per_second, delay_ms, loss, queue_ms) = match name {
            "lan" => (None, 1, 0.0, 50),
            "broadband" => (Some(5_000_000), 15, 0.001, 100),
            "slow" => (Some(1_000_000), 40, 0.005, 200),
            "very-slow" => (Some(256_000), 150, 0.01, 400),
            _ => return None,
        };
        Some(Self {
            bits_per_second,
            one_way_delay: Duration::from_millis(delay_ms),
            loss,
            queue_limit: Duration::from_millis(queue_ms),
        })
    }
}

/// Why [`Shaper::new`] refused a [`Link`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LinkError {
    /// The bandwidth is 0, so no packet could ever leave.
    ZeroBandwidth,
    /// The loss rate is not a number from 0 to 1.
    LossOutOfRange,
    /// The one-way delay is over [`Link::MAX_ONE_WAY_DELAY`].
    DelayTooLong,
}

impl fmt::Display for LinkError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::ZeroBandwidth => "the bandwidth must not be 0",
            Self::LossOutOfRange => "the loss rate must be from 0 to 1",
            Self::DelayTooLong => "the one-way delay is too long",
        })
    }
}

impl std::error::Error for LinkError {}

/// What happens to one packet.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Decision {
    /// The packet arrives at the far end at this time.
    Release(Instant),
    /// The packet is lost at random.
    Lost,
    /// The packet is dropped because it would wait longer than the queue limit.
    Overflow,
}

/// IPv4 (20 bytes) and UDP (8 bytes) headers.
const HEADER_BYTES: f64 = 28.0;

/// Used in place of a seed of 0, from which xorshift can only produce zeros.
const ZERO_SEED: u64 = 0x9E37_79B9_7F4A_7C15;

/// Decides what one direction of a [`Link`] does with each packet.
///
/// The same link, seed, start time and packets always give the same decisions.
#[derive(Debug)]
pub struct Shaper {
    link: Link,
    rng: u64,
    next_free: Instant,
}

impl Shaper {
    /// Creates a shaper for a link that is free from `start` on. A link with unlimited
    /// bandwidth is always free.
    ///
    /// The seed chooses which packets are lost. Any value works, and 0 stands for a fixed other
    /// seed. The first random numbers from a very small seed such as 1 are close to 0, which
    /// loses the first packet at almost any loss rate, so prefer a seed with many bits set.
    ///
    /// # Errors
    ///
    /// Returns a [`LinkError`] if a setting of the link is out of range.
    pub fn new(link: Link, seed: u64, start: Instant) -> Result<Self, LinkError> {
        if link.bits_per_second == Some(0) {
            return Err(LinkError::ZeroBandwidth);
        }
        // Also false for NaN.
        if !(0.0..=1.0).contains(&link.loss) {
            return Err(LinkError::LossOutOfRange);
        }
        if link.one_way_delay > Link::MAX_ONE_WAY_DELAY {
            return Err(LinkError::DelayTooLong);
        }
        Ok(Self {
            link,
            rng: if seed == 0 { ZERO_SEED } else { seed },
            next_free: start,
        })
    }

    /// Decides what happens to a packet with this many bytes of UDP payload that enters the link
    /// at `now`.
    ///
    /// Call it once for each packet, in order of arrival.
    pub fn decide(&mut self, payload_len: u16, now: Instant) -> Decision {
        // xorshift64: good enough for loss decisions
        self.rng ^= self.rng << 13;
        self.rng ^= self.rng >> 7;
        self.rng ^= self.rng << 17;
        if (self.rng as f64 / u64::MAX as f64) < self.link.loss {
            return Decision::Lost;
        }
        let start = self.next_free.max(now);
        self.next_free = match self.link.bits_per_second {
            Some(bps) => {
                if start - now > self.link.queue_limit {
                    return Decision::Overflow;
                }
                let bits = (f64::from(payload_len) + HEADER_BYTES) * 8.0;
                start + Duration::from_secs_f64(bits / bps as f64)
            }
            None => now,
        };
        Decision::Release(self.next_free + self.link.one_way_delay)
    }
}
