//! Exact tests of the link model. Time is an argument, so nothing here sleeps.

use std::time::{Duration, Instant};

use netem::{Decision, Link, LinkError, Shaper};

const MS: Duration = Duration::from_millis(1);

#[test]
fn profiles_have_the_values_measured_in_the_spike() {
    let expected = [
        ("lan", None, 1, 0.0, 50),
        ("broadband", Some(5_000_000), 15, 0.001, 100),
        ("slow", Some(1_000_000), 40, 0.005, 200),
        ("very-slow", Some(256_000), 150, 0.01, 400),
    ];
    for (name, bits_per_second, delay_ms, loss, queue_ms) in expected {
        let link = Link {
            bits_per_second,
            one_way_delay: delay_ms * MS,
            loss,
            queue_limit: queue_ms * MS,
        };
        assert_eq!(Link::profile(name), Some(link), "{name}");
    }
}

#[test]
fn unknown_profile_is_none() {
    for name in ["", "LAN", "slow ", "fibre"] {
        assert_eq!(Link::profile(name), None, "{name:?}");
    }
}

/// 1 Mbit/s and 10 ms of delay. A 1222 byte payload is 1250 bytes with its headers, which is
/// 10,000 bits and takes exactly 10 ms to send.
const ONE_MBIT: Link = Link {
    bits_per_second: Some(1_000_000),
    one_way_delay: Duration::from_millis(10),
    loss: 0.0,
    queue_limit: Duration::from_millis(20),
};
const TEN_MS_PACKET: u16 = 1222;

fn shaper(link: Link, start: Instant) -> Shaper {
    Shaper::new(link, 1, start).expect("valid link")
}

#[test]
fn packet_leaves_after_its_transmission_time_and_the_delay() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    assert_eq!(s.decide(TEN_MS_PACKET, t), Decision::Release(t + 20 * MS));
}

#[test]
fn empty_payload_still_costs_28_header_bytes() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    let transmission = Duration::from_micros(28 * 8);
    assert_eq!(
        s.decide(0, t),
        Decision::Release(t + transmission + 10 * MS)
    );
}

#[test]
fn packets_sent_together_leave_one_transmission_time_apart() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    let releases = [(); 3].map(|()| s.decide(TEN_MS_PACKET, t));
    assert_eq!(
        releases,
        [20, 30, 40].map(|ms| Decision::Release(t + ms * MS))
    );
}

#[test]
fn idle_time_is_not_saved_up() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    s.decide(TEN_MS_PACKET, t);
    let later = t + 500 * MS;
    assert_eq!(
        s.decide(TEN_MS_PACKET, later),
        Decision::Release(later + 20 * MS)
    );
    assert_eq!(
        s.decide(TEN_MS_PACKET, later),
        Decision::Release(later + 30 * MS)
    );
}

#[test]
fn link_is_free_from_the_start_time() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t + 5 * MS);
    assert_eq!(s.decide(TEN_MS_PACKET, t), Decision::Release(t + 25 * MS));
}

#[test]
fn unlimited_link_only_adds_the_delay() {
    let t = Instant::now();
    let link = Link {
        bits_per_second: None,
        queue_limit: Duration::ZERO,
        ..ONE_MBIT
    };
    // A link without a bandwidth is never busy, not even before its start time.
    let mut s = shaper(link, t + 5 * MS);
    for _ in 0..3 {
        assert_eq!(s.decide(u16::MAX, t), Decision::Release(t + 10 * MS));
    }
}

#[test]
fn packet_may_wait_exactly_the_queue_limit_and_no_longer() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    // The link is now busy until t + 30 ms and the queue limit is 20 ms.
    for _ in 0..3 {
        s.decide(TEN_MS_PACKET, t);
    }
    let just_too_early = t + 10 * MS - Duration::from_nanos(1);
    assert_eq!(s.decide(TEN_MS_PACKET, just_too_early), Decision::Overflow);
    assert_eq!(
        s.decide(TEN_MS_PACKET, t + 10 * MS),
        Decision::Release(t + 50 * MS)
    );
}

#[test]
fn overflowed_packets_use_no_bandwidth() {
    let t = Instant::now();
    let mut s = shaper(ONE_MBIT, t);
    let decisions = [(); 6].map(|()| s.decide(TEN_MS_PACKET, t));
    assert_eq!(decisions[3..], [Decision::Overflow; 3]);
    let later = t + 30 * MS;
    assert_eq!(
        s.decide(TEN_MS_PACKET, later),
        Decision::Release(later + 20 * MS)
    );
}

/// Positions of the packets lost out of the first `packets`, on an otherwise perfect link.
fn losses(loss: f64, seed: u64, packets: usize) -> Vec<usize> {
    let t = Instant::now();
    let link = Link {
        bits_per_second: None,
        loss,
        ..ONE_MBIT
    };
    let mut s = Shaper::new(link, seed, t).expect("valid link");
    (0..packets)
        .filter(|_| s.decide(100, t) == Decision::Lost)
        .collect()
}

const SPIKE_DOWN_SEED: u64 = 0x9E37_79B9_7F4A_7C15;
const SPIKE_UP_SEED: u64 = 0xD1B5_4A32_D192_ED03;

/// The expected positions come from running the spike's original lines on their own.
#[test]
fn spike_seeds_lose_the_same_packets_as_the_spike_did() {
    assert_eq!(
        losses(0.005, SPIKE_DOWN_SEED, 2000),
        [145, 165, 274, 405, 473, 590, 610, 679, 985, 1090, 1459]
    );
    assert_eq!(
        losses(0.005, SPIKE_UP_SEED, 2000),
        [
            79, 226, 279, 311, 318, 467, 713, 834, 1086, 1412, 1844, 1976
        ]
    );
}

#[test]
fn loss_of_one_loses_every_packet() {
    assert_eq!(losses(1.0, SPIKE_DOWN_SEED, 10_000).len(), 10_000);
}

#[test]
fn loss_of_zero_loses_nothing() {
    assert_eq!(losses(0.0, SPIKE_DOWN_SEED, 10_000), []);
}

#[test]
fn measured_loss_is_close_to_the_setting() {
    for (loss, allowed) in [
        (0.001, 60..=140),
        (0.01, 900..=1100),
        (0.5, 49_000..=51_000),
    ] {
        let lost = losses(loss, SPIKE_DOWN_SEED, 100_000).len();
        assert!(allowed.contains(&lost), "{lost} of 100,000 lost at {loss}");
    }
}

#[test]
fn the_seed_decides_the_losses() {
    let first = losses(0.1, 42, 1000);
    assert_eq!(losses(0.1, 42, 1000), first);
    assert_ne!(losses(0.1, 43, 1000), first);
}

#[test]
fn seed_of_zero_still_gives_random_losses() {
    let lost = losses(0.5, 0, 100_000).len();
    assert!(
        (49_000..=51_000).contains(&lost),
        "{lost} of 100,000 lost at 0.5"
    );
}

#[test]
fn lost_packets_use_no_bandwidth() {
    let t = Instant::now();
    let link = Link {
        loss: 0.5,
        queue_limit: Duration::from_secs(60),
        ..ONE_MBIT
    };
    let mut s = Shaper::new(link, SPIKE_DOWN_SEED, t).expect("valid link");
    let decisions: Vec<_> = (0..100).map(|_| s.decide(TEN_MS_PACKET, t)).collect();
    let released: Vec<_> = decisions.iter().filter(|d| **d != Decision::Lost).collect();
    assert!(
        (1..100).contains(&released.len()),
        "{} released",
        released.len()
    );
    for (i, decision) in released.into_iter().enumerate() {
        let sent = 10 * (i as u32 + 1);
        assert_eq!(*decision, Decision::Release(t + (sent + 10) * MS));
    }
}

/// Every packet draws one random number, even when the queue is full, so the same packets are
/// lost whatever the bandwidth.
#[test]
fn loss_is_decided_before_the_queue() {
    let t = Instant::now();
    let link = Link {
        loss: 0.5,
        queue_limit: Duration::ZERO,
        ..ONE_MBIT
    };
    let mut s = Shaper::new(link, SPIKE_DOWN_SEED, t).expect("valid link");
    let decisions: Vec<_> = (0..1000).map(|_| s.decide(TEN_MS_PACKET, t)).collect();
    let lost: Vec<_> = (0..1000)
        .filter(|i| decisions[*i] == Decision::Lost)
        .collect();
    assert_eq!(lost, losses(0.5, SPIKE_DOWN_SEED, 1000));
    let overflowed = decisions
        .iter()
        .filter(|d| **d == Decision::Overflow)
        .count();
    assert_eq!(overflowed, 1000 - lost.len() - 1);
}

fn rejection(link: Link) -> Option<LinkError> {
    Shaper::new(link, 1, Instant::now()).err()
}

#[test]
fn loss_outside_zero_to_one_is_rejected() {
    for loss in [-0.001, 1.001, f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let link = Link { loss, ..ONE_MBIT };
        assert_eq!(rejection(link), Some(LinkError::LossOutOfRange), "{loss}");
    }
}

#[test]
fn zero_bandwidth_is_rejected() {
    let link = Link {
        bits_per_second: Some(0),
        ..ONE_MBIT
    };
    assert_eq!(rejection(link), Some(LinkError::ZeroBandwidth));
}

#[test]
fn delay_over_the_maximum_is_rejected() {
    for one_way_delay in [
        Link::MAX_ONE_WAY_DELAY + Duration::from_nanos(1),
        Duration::MAX,
    ] {
        let link = Link {
            one_way_delay,
            ..ONE_MBIT
        };
        assert_eq!(
            rejection(link),
            Some(LinkError::DelayTooLong),
            "{one_way_delay:?}"
        );
    }
}

#[test]
fn rejections_name_the_setting_at_fault() {
    for (error, setting) in [
        (LinkError::ZeroBandwidth, "bandwidth"),
        (LinkError::LossOutOfRange, "loss"),
        (LinkError::DelayTooLong, "delay"),
    ] {
        assert!(error.to_string().contains(setting), "{error:?}: {error}");
    }
}

#[test]
fn slowest_accepted_link_does_not_panic() {
    let t = Instant::now();
    let link = Link {
        bits_per_second: Some(1),
        one_way_delay: Link::MAX_ONE_WAY_DELAY,
        loss: 0.0,
        queue_limit: Duration::MAX,
    };
    let mut s = shaper(link, t);
    let transmission = Duration::from_secs((65_535 + 28) * 8);
    for sent in 1..=1000 {
        let release = t + sent * transmission + Link::MAX_ONE_WAY_DELAY;
        assert_eq!(s.decide(u16::MAX, t), Decision::Release(release));
    }
}
