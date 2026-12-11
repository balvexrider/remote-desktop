# Remote desktop application: technical feasibility study

Date: 11 December 2026
Status: route B chosen on 11 December 2026 (own proprietary core on permissively licensed libraries). Nothing is built yet.

## 1. Summary and recommendation

The project is technically feasible. Every building block exists as mature open-source software or as an operating system API, and RustDesk, an open-source project built by a small team, already ships a working TeamViewer-style product on Windows, macOS, Linux, Android and iOS. The video pipeline is not the hardest part. The hard parts are platform permissions (macOS, Android, iOS), network edge cases (corporate firewalls, carrier-grade NAT), security against both attackers and scammers, and distribution (code signing, store policies, antivirus false positives).

The first decision is a business one, and it decides the technical route:

| Route | What it means | Time to a branded beta | Main constraint |
|---|---|---|---|
| A. Fork RustDesk | Rebrand and extend an existing AGPL-3.0 product | About 4 to 6 months | You must publish the source code of your client and server changes under AGPL-3.0 |
| B. Build your own core on permissively licensed libraries | Own Rust core, WebRTC transport, Flutter UI | About 9 to 12 months to MVP | Larger team and budget, but you own the code and can keep it closed |
| C. Build fully from scratch, including transport and codecs | Own protocol, own congestion control | 2 years or more | Highest cost and risk for no clear gain |

Recommendation: route B if you want a proprietary commercial product, route A if you are content to be open source and make money from hosting, support and enterprise features (which is how RustDesk itself is funded). Route C is not recommended. Section 9 explains the cost of each.

The rest of this document assumes route B, because it is the one that needs an architecture. Most of the platform, security and infrastructure findings apply to route A as well.

## 2. Platform capabilities and limits

"Host" means the device being viewed or controlled. "Controller" means the device doing the viewing.

| Platform | As controller | Host: screen view | Host: mouse and keyboard control | Unattended access |
|---|---|---|---|---|
| Windows | Full | Full | Full, including UAC prompts and the login screen | Full |
| macOS | Full | Yes, after the user grants Screen Recording | Yes, after the user grants Accessibility | Yes, after one-time manual setup, with a permission renewal risk |
| Android | Full | Yes, but the user must consent each session | Partial, through an Accessibility Service | Very limited without enterprise or manufacturer support |
| iOS | Full | Only while the user runs a screen broadcast | Not possible | Not possible |

### Windows

Windows is the easiest and most important host platform.

- Screen capture: DXGI Desktop Duplication (fast, GPU textures, gives dirty rectangles and move rectangles for free) with Windows.Graphics.Capture as the fallback.
- Input: `SendInput`. Windows blocks a normal process from sending input to elevated windows (User Interface Privilege Isolation). The standard solution, used by the commercial products, is a Windows service running as SYSTEM that starts a helper process inside the user's session. That helper can also reach the secure desktop, so UAC prompts and the login screen work. Ctrl+Alt+Del needs `SendSAS` from the service.
- Hardware encoders: NVIDIA NVENC, AMD AMF and Intel Quick Sync, all reachable through Media Foundation or vendor SDKs.
- Distribution: code signing is required in practice. Microsoft's Artifact Signing service (formerly Trusted Signing) is open to organisations in the UK, but individual developers only in the US and Canada, so you would need to sign as a registered company. Remote access tools are often flagged by antivirus products as potentially unwanted software, so plan time for vendor submissions.

### macOS

- Screen capture: ScreenCaptureKit. Requires the Screen Recording permission, which the user must grant by hand in System Settings. It cannot be granted silently, even by MDM for most cases.
- Input: posting `CGEvent`s requires the Accessibility permission, also granted by hand.
- Permission renewal: since macOS Sequoia, apps using screen capture get a re-approval prompt that the user must confirm, with "Allow For One Month" as the option. On an unattended Mac nobody is there to click it. Apple offers a Persistent Content Capture entitlement for VNC-style apps (macOS 14.4 and later), requested through Apple's entitlement form. One remote support vendor (N-able) documents a separate "Remote Desktop Access" permission on macOS 15 and 26 that does not expire monthly. Apple's own documentation on this was not found, so this must be confirmed in the first weeks by requesting the entitlement and testing on macOS 26.
- Login window and fast user switching: needs a LaunchDaemon plus a helper that runs in the login window context. This is one of the fiddliest parts of the whole project.
- Hardware encoding: VideoToolbox (H.264, HEVC). AV1 hardware encoding on Apple silicon could not be confirmed from Apple sources, so treat AV1 on Macs as software-only for planning.

### Android

- Screen capture: MediaProjection. Since Android 14, the user must approve every capture session, and a consent token can be used only once. Apps must also declare the `mediaProjection` foreground service type and complete a Play Console declaration for it.
- Input: there is no public input-injection API for normal apps. The usual approach is an Accessibility Service using `dispatchGesture` for taps and swipes, plus global actions (Back, Home, Recents) and text insertion into focused fields. Physical-keyboard style input is limited.
- Google Play policy: apps that use an Accessibility Service but are not accessibility tools must submit a policy declaration and show a prominent disclosure with consent. Google's November 2025 policy preview prohibits using the API to let an app autonomously start and carry out actions. A remote-control feature driven by a human operator is a different case, but this needs checking with Google's declaration process before you build it. Android also restricts accessibility settings for sideloaded apps.
- Unattended access: because every capture needs fresh consent, true unattended access is only realistic on enterprise-managed devices (device owner mode) or through manufacturer SDKs such as Samsung Knox. A low frame rate fallback using the Accessibility screenshot API is possible but is a stretch goal.
- Sideloading: Google's developer verification rules took effect on 30 September 2026 in Brazil, Indonesia, Singapore and Thailand, with global expansion planned for 2027. If you distribute outside Play, register as a verified developer early.

### iOS

- Screen view: only through a ReplayKit Broadcast Upload Extension. The user has to start the broadcast from Control Centre each time. The extension has a hard 50 MB memory limit, so encoding must use the VideoToolbox hardware H.264 encoder and frames should be downscaled (developers report 720p as safe on iPad).
- Control: iOS has no public API for injecting touches or keystrokes into other apps. Remote control of an iPhone or iPad is not possible for any third-party app, including TeamViewer and AnyDesk.
- Unattended access: not possible.
- As a controller, iOS is a first-class platform.

### Platform conclusion

Windows and macOS hosts give you the product. Android host support is worth doing for IT support use cases but with honest limits. iOS host support is view-only screen sharing and should come last. All four platforms work well as controllers.

## 3. Feature complexity

| Feature | Complexity | Notes |
|---|---|---|
| Real-time screen streaming | High | Capture, encode, transport, decode and render per platform. Most of the engineering time goes here. |
| Remote mouse and keyboard | Medium on desktop, high on Android | Keyboard layouts and special keys (AltGr, dead keys, Cmd versus Ctrl mapping) take longer than expected. |
| LAN connections | Low | ICE finds local addresses automatically. A LAN-only mode with no internet needs local discovery (mDNS) and pre-paired keys. |
| WAN connections and NAT traversal | High | Reusable libraries solve most of it. The remaining edge cases (UDP blocked, symmetric NAT) need TURN over TLS on port 443. |
| File transfer | Medium | Chunking, resume, integrity checks, consent prompts, and not starving the video stream. |
| Remote screenshot | Low | A lossless capture of one frame sent over the reliable channel. |
| Low-bandwidth optimisation | High | Adaptive bitrate, frame rate and resolution, cursor separation, idle refinement. See section 5. |
| Reconnection | Medium | ICE restart on network change plus session resumption keys. |
| Authentication and encryption | High | Most of it is library work, but the design must be right first time. See section 6. |
| Unattended access | High | Windows service, macOS daemon and helper, key management, permission profiles. |
| Cross-platform UI | Medium | Flutter covers all four platforms. The remote-view renderer is the hard part. |
| Login screen and UAC access | High on Windows, very high on macOS | |
| Multi-monitor | Medium | |
| Clipboard sync | Low for text, medium for files and images | |

## 4. Architecture and technology selection

### 4.1 Components

```
                 +--------------------------------------+
                 |  Rendezvous / API service (Rust)     |
                 |  accounts, devices, presence,        |
                 |  signalling, TURN credentials, audit |
                 |  PostgreSQL                           |
                 +-----------+--------------------------+
                  WebSocket  |  (TLS)        |
          +------------------+               +-------------------+
          |                                                      |
+---------v----------+    direct P2P (WebRTC, UDP)    +----------v---------+
|   Controller app   |<------------------------------>|     Host agent     |
|   Flutter UI       |         or via TURN relay      |  service / daemon  |
|   Rust core        |<---------+          +--------->|  Rust core         |
+--------------------+          |          |          +--------------------+
                         +------+----------+---+
                         | TURN relay (coturn) |
                         | several regions     |
                         +---------------------+
```

- One shared Rust core library (protocol, crypto, session state, file transfer, codec wrappers, networking) compiled for all four platforms.
- A thin native layer per platform for capture, input injection, hardware encoders and OS integration (Windows service, macOS LaunchDaemon, Android foreground and accessibility services, iOS broadcast extension).
- A Flutter UI shared across platforms, talking to the Rust core through `flutter_rust_bridge`. RustDesk uses the same Flutter plus Rust split, which is evidence the approach works for this kind of product.
- The host agent runs headless and separate from the UI, so it keeps working when no one is logged in.
- A rendezvous and API service (Rust, sharing protocol and crypto code with the clients).
- TURN relays in a few regions.

### 4.2 Languages and frameworks

| Area | Choice | Why |
|---|---|---|
| Core | Rust | Memory safety in a network-facing program that runs as SYSTEM or root, near-C performance, good cross-compilation to all four targets, strong crypto ecosystem. |
| UI | Flutter | One UI code base for Windows, macOS, Android and iOS. Native per-platform UIs (WinUI, SwiftUI, Compose) would roughly double UI work. |
| Platform glue | C++/Rust on Windows, Swift on Apple, Kotlin on Android | Each OS's capture and input APIs are easiest to use from its own language. |
| Backend | Rust (axum or similar) | Shares message definitions, crypto and PAKE code with clients. Go is a reasonable alternative if the backend developer prefers it. |
| Messages | Protocol Buffers (`prost`) | Compact, versioned, works across languages. Older clients ignore unknown fields, which keeps old versions working. |

### 4.3 Design patterns

- Protocol and session logic written as sans-IO state machines (inputs in, actions out, no sockets or clocks inside). This makes the protocol testable without a network and makes reconnection logic deterministic.
- A pipeline of stages connected by bounded channels: capture, convert, encode, packetise, send. Bounded channels mean a slow network drops frames instead of building latency.
- Ports and adapters for platform code: one interface each for screen capture, input injection and encoding, with one implementation per OS.
- Capability negotiation at session start (codecs, features, protocol version) so old and new app versions can talk to each other.

### 4.4 Transport: WebRTC

Recommendation: WebRTC, using Google's `libwebrtc` (BSD licence), with `str0m` (MIT, a sans-IO Rust WebRTC library) evaluated in the first spike as a lighter alternative.

WebRTC already solves most of the hard networking problems:

- ICE with STUN and TURN for NAT traversal, including LAN, direct internet, and relayed paths, with ICE restart when the network changes.
- Encryption by default (DTLS and SRTP).
- Congestion control and bandwidth estimation (transport-wide congestion control), retransmission (NACK), forward error correction and keyframe requests.
- Data channels, both reliable and unreliable, for input, clipboard, file transfer and control messages.
- A browser can join the same session, which gives you a zero-install web controller later.

Google's own Chrome Remote Desktop runs on WebRTC and Chromium includes a remoting-specific AV1 encoder, so the approach is proven at scale for this exact use.

Alternatives considered:

- Custom protocol over QUIC (for example `quinn`). Good multiplexing and TLS 1.3, but you would write your own real-time rate control, FEC and NAT traversal. More control, a year more work.
- RDP (FreeRDP, IronRDP). Excellent graphics codecs for desktops, but not designed for P2P or NAT traversal and heavily Windows-shaped.
- VNC (RFB). Simple but inefficient on slow links compared with modern video codecs.

The LiveKit Rust SDK repository wraps `libwebrtc` with prebuilt binaries for all target platforms, which could save weeks of build engineering. Whether that wrapper is usable on its own without LiveKit's server was not confirmed, so check it in the spike.

### 4.5 Channels inside a session

| Channel | Type | Contents |
|---|---|---|
| Video | SRTP media track | Encoded screen frames |
| Audio (later) | SRTP media track | Opus |
| Control | Reliable, ordered data channel | Session commands, keyboard events, clipboard, cursor shapes, screenshot requests |
| Pointer | Unreliable, unordered data channel | Mouse position (only the latest value matters) |
| Files | Reliable data channel with its own flow control and lower priority | File chunks |

Keyboard events must be reliable: a lost "key up" leaves a key stuck down on the host.

### 4.6 Screen capture and encoding

| Platform | Capture API | Hardware encoders |
|---|---|---|
| Windows | DXGI Desktop Duplication, Windows.Graphics.Capture | NVENC, AMF, Quick Sync via Media Foundation |
| macOS | ScreenCaptureKit | VideoToolbox |
| Android | MediaProjection | MediaCodec |
| iOS | ReplayKit broadcast extension | VideoToolbox |

Codec strategy:

1. H.264 as the baseline. Every target has hardware encode and decode for it and browsers support it in WebRTC. Use Cisco's OpenH264 binary as the software fallback: when Cisco distributes the binary, Cisco covers the H.264 patent royalties. Encoders provided by the operating system (Media Foundation, VideoToolbox, MediaCodec) are generally treated as licensed by the OS vendor. Confirm both points with a lawyer before launch.
2. AV1 as the low-bandwidth mode. AV1 has screen-content tools (palette mode, intra block copy) that suit text and user interfaces. Google reports that libaom's real-time mode at speed 10 gives 45% better compression than VP9 at speed 7 while running 35% faster. Use hardware AV1 encoding where the GPU offers it and software encoding (libaom or SVT-AV1) otherwise, with `dav1d` for decoding. AV1 is royalty-free under the AOMedia patent licence.
3. VP9 (libvpx) as an optional fallback.

The codec is negotiated per session based on what both ends support.

### 4.7 Remote input

| Platform | Mouse | Keyboard |
|---|---|---|
| Windows | `SendInput` from a helper started by the SYSTEM service | `SendInput` with scan codes, `SendSAS` for Ctrl+Alt+Del |
| macOS | `CGEventPost` | `CGEventPost` with key codes and layout translation |
| Android | `dispatchGesture` via Accessibility Service | Text insertion into focused fields and global actions |
| iOS | Not possible | Not possible |

Send keyboard events as physical scan codes plus the character, and let the host decide which to use, so different keyboard layouts on each end behave. The `enigo` crate (MIT) is a useful starting point for desktop input.

### 4.8 File transfer

- Runs over its own reliable data channel, so it inherits the session encryption.
- Files are split into chunks with a SHA-256 hash per file (and per chunk for resume). The receiver verifies before renaming the temporary file into place.
- Resume after reconnection from the last confirmed chunk.
- The host user approves incoming transfers in attended sessions. Unattended permission profiles decide whether transfers are allowed and to which folders.
- Received files are never opened or executed automatically.
- File traffic gets a lower priority than video and input, so a large upload does not freeze the screen.

### 4.9 Connection management and reconnection

- The signalling WebSocket reconnects with exponential backoff and jitter.
- WebRTC detects a dead path through ICE consent checks and triggers an ICE restart on network change (for example Wi-Fi to mobile data).
- Each session has a resumption key. Within a short window (around 60 seconds, to be tuned) the controller can rejoin without asking the host user again. After the window it needs full authentication.
- The host keeps the capture pipeline warm during the window, so the picture returns instantly.
- TURN over TLS on port 443 is always offered as the last resort for networks that block UDP.

## 5. Performance on slow connections

These are the design targets. They should be measured in the first spike using a network emulator (Network Link Conditioner on macOS, `tc netem` on Linux).

| Link | Target experience |
|---|---|
| 256 kbit/s, 300 ms round trip | Usable for typing and admin work at a low frame rate |
| 1 to 2 Mbit/s | Comfortable office work |
| LAN | 60 frames per second at full resolution |

Techniques, roughly in order of impact:

1. Send nothing when nothing changes. Use the OS's dirty-rectangle information and skip encoding identical frames. An idle desktop should cost almost no bandwidth.
2. Send the cursor separately. Cursor shape goes over the reliable channel once, position over the unreliable channel. The controller draws the cursor locally, so pointer movement feels instant even when video lags.
3. Adapt three things together: bitrate, frame rate and resolution. On a poor link, lower the frame rate first (text stays sharp), then resolution.
4. Refine when idle. When the screen stops changing, send one high-quality frame so text becomes crisp, as RDP and Parsec do.
5. Avoid full keyframes after the start. Use intra refresh or long-term reference frames, because large keyframes cause bitrate spikes and stalls on slow links.
6. Use the AV1 screen-content mode where the CPU or GPU allows it.
7. Tune FEC by measured packet loss, and rely on NACK retransmission when the round trip is short.
8. Use a short jitter buffer and render the newest frame. In remote control, a late frame is worth less than a dropped one.
9. Keep clipboard as text where possible and compress control messages.
10. Let the user pick a "speed" or "quality" preference, with an automatic default.

Latency budget for one frame (targets): capture under 5 ms, hardware encode under 10 ms, network time equal to half the round trip, decode under 5 ms, display up to one refresh interval.

## 6. Security architecture

Design principle: the servers are trusted to route connections, never to read sessions or to grant access on their own. A full compromise of the rendezvous server should allow denial of service at worst, not spying on screens or connecting to unattended devices.

Both market leaders have been breached at the company level (AnyDesk's production systems in early 2024, which forced it to revoke its code-signing certificate, and TeamViewer's corporate network in mid-2024). That is the attack you design against.

### 6.1 Device identity and key storage

- Each installation generates an identity key pair on first run. The private key never leaves the device.
- Use P-256 keys so they can live in hardware where available: TPM via Windows CNG, the Secure Enclave on Apple devices, Android Keystore with StrongBox. Hardware modules generally support P-256 and often do not support Ed25519.
- Where no hardware key store exists, use the OS-protected store: DPAPI on Windows, Keychain on Apple devices.
- The server stores only public keys.

### 6.2 End-to-end encryption and stopping server-in-the-middle attacks

WebRTC already encrypts media and data with DTLS and SRTP. The weak point in a normal WebRTC app is that the signalling server passes the DTLS certificate fingerprints between peers, so a malicious server could swap them and sit in the middle. To close that gap:

- For unattended access between known devices: each peer signs its DTLS fingerprint with its identity key. The other side checks the signature against the public key it pinned when the devices were paired, not against what the server says.
- For attended access with a one-time code: the host shows a short random code. Both sides run a PAKE (password-authenticated key exchange) over the signalling channel using that code, and use the result to authenticate the DTLS fingerprints. CPace or SPAKE2 (RFC 9382) fit this case. The server never sees the code in a form it can test offline, so it cannot guess it, and an attacker only gets one online guess per session attempt.
- Optional short authentication string: both screens show the same few words, for high-security customers.

### 6.3 Account authentication and authorisation

- Accounts with passwords handled by OPAQUE (RFC 9807, July 2025), so the server never receives the password, or a standard Argon2id hash as the simpler fallback.
- Multi-factor authentication: passkeys (WebAuthn) and TOTP. Required for any account that has unattended access to devices.
- Organisations, roles and device groups. Permission profiles per grant: view only, control, file transfer, clipboard, restart, unattended.
- The host enforces permissions locally. The server's view of permissions is a convenience for the UI, never the final decision.

### 6.4 Device pairing for unattended access

1. The owner installs the host agent and signs in on that device, or enters a pairing code shown in the controller.
2. The devices exchange and pin each other's public keys, with an optional confirmation code shown on both screens.
3. The host stores the allowed controller keys or account IDs with their permission profile.
4. Every unattended connection is authenticated by device keys plus a fresh account login with MFA.
5. Owners can revoke a pairing from either side or from the web console, effective immediately.

### 6.5 Session management

- Short-lived session tokens, idle timeout, maximum session length set by the organisation.
- A clear, always-visible indicator on the host while a session is active, with a one-click disconnect.
- Re-authentication after the resumption window expires.

### 6.6 Protection against unauthorised access and scams

Tech support scams are the biggest real-world abuse of remote desktop tools, and app stores and antivirus vendors judge you on how you handle them.

- Rate-limit connection attempts per device ID and per source, and lock out after repeated failed codes.
- Device IDs are not secrets. Never treat knowing an ID as permission.
- One-time codes expire quickly and work once.
- Warn the host user on first incoming connections from unknown controllers, and in plain language ("Only continue if you started this support call yourself").
- Attended sessions cannot blank the host screen or block host input.
- An in-app "report abuse" button that ends the session and flags the controller account.
- Account reputation and abuse monitoring on the server side, using metadata only.

### 6.7 Logging

- Host side: a local log of every session (who, when, from which device, which permissions, files transferred), viewable by the device owner.
- Server side: connection metadata only (account, device, time, duration, relay or direct, bytes, features used). Never screen content or keystrokes.
- Audit entries are append-only and hash-chained so tampering is detectable.
- A defined retention period and a data protection review under UK GDPR, since these logs are personal data.
- Optional session recording for business customers, stored on the controller side with clear notice to the host user, in a later phase.

### 6.8 Supply chain and updates

- Signing keys kept in an HSM or cloud signing service, never on build machines.
- Signed update manifests verified by the app before installing (The Update Framework, or a simple signed manifest), separate from OS code signing.
- Reproducible builds and a software bill of materials.
- An external penetration test and cryptographic design review before public launch.

## 7. What to reuse

| Need | Reuse | Licence |
|---|---|---|
| WebRTC stack | `libwebrtc` (Google) or `str0m` | BSD-3-Clause / MIT |
| TURN and STUN server | coturn, or eturnal | BSD / Apache-2.0 |
| H.264 software codec | OpenH264 (Cisco binary) | BSD-2-Clause, royalties covered by Cisco for its binary |
| AV1 | libaom or SVT-AV1 for encode, dav1d for decode | BSD-style plus AOMedia patent licence |
| VP9 | libvpx | BSD |
| Crypto | RustCrypto crates, `rustls`, `opaque-ke`, `spake2` | MIT / Apache-2.0 |
| UI | Flutter, `flutter_rust_bridge` | BSD-3-Clause / MIT |
| Desktop input | `enigo` | MIT |
| Messages | `prost` (Protocol Buffers) | Apache-2.0 |
| Database | PostgreSQL | PostgreSQL licence |

Build yourselves: the session protocol, capture and encode pipeline glue, adaptive streaming logic, host agents and OS integration, pairing and permission model, the UI and the backend.

RustDesk's source code is a useful reference for how others solved the same platform problems. If you choose route B, do not copy its code: it is AGPL-3.0, and copied code would bring that licence into your product. Reading it to understand an approach is fine, but keep a record of where your own implementations came from.

## 8. Infrastructure

### 8.1 What you need

| Component | Purpose | MVP setup |
|---|---|---|
| Rendezvous and API service | Device registry, presence, signalling, accounts, permissions, TURN credentials, audit | One small VPS, then two behind a load balancer |
| PostgreSQL | Users, organisations, devices and public keys, grants, audit events | On the same VPS at first, with daily off-site backups |
| STUN | Lets peers learn their public address | Built into the rendezvous service, or Cloudflare's free STUN |
| TURN relays | Relay traffic when direct connection fails | Two or three small VPS in different regions running coturn, or Cloudflare Realtime TURN |
| Update and download hosting | Installers and signed update manifests | Object storage with free egress (for example Cloudflare R2) or GitHub Releases |
| Monitoring | Uptime, relay load, error rates | Prometheus and Grafana on a small VPS |
| Email | Account verification and security alerts | Any transactional email provider |

Presence can live in memory while there is one rendezvous server. Add Redis (or Valkey) or NATS only when you run several.

TURN relays should hand out short-lived credentials issued by the API (coturn supports this through a shared secret), so relays cannot be used by strangers as free bandwidth.

### 8.2 Bandwidth model for relays

Relays are the only part of the system whose cost grows with usage. These figures are planning assumptions, to be replaced with measurements from the beta:

- Average stream while a session is active: 1 Mbit/s, which is about 0.45 GB per session hour.
- Share of sessions that need a relay: plan for 25%. Corporate networks and mobile carriers push this up, home broadband pulls it down.

| Relayed session hours per month | Relay traffic | Cloudflare Realtime TURN | Self-hosted on Hetzner EU |
|---|---|---|---|
| 1,000 | About 450 GB | Free (first 1,000 GB free) | Within one VPS's included traffic |
| 10,000 | About 4.5 TB | About US$175 a month | Within one VPS's included traffic (20 TB) |
| 100,000 | About 45 TB | About US$2,200 a month | Three VPS, or extra traffic billed per TB |

Published prices used:

- Cloudflare Realtime TURN: US$0.05 per GB, first 1,000 GB a month free.
- Hetzner Cloud EU servers include 20 TB of traffic. A CX23 costs about €5.49 a month plus €0.50 for IPv4 after Hetzner's 15 June 2026 price adjustment. US and Singapore locations include far less traffic. Hetzner raised prices twice in 2026, so check current prices before ordering.

Recommendation: start with Cloudflare TURN for global coverage with no servers to run, and add self-hosted EU relays when monthly relay traffic passes about 2 TB. Avoid AWS, Azure and Google Cloud for relays because their egress pricing is much higher.

### 8.3 Fixed costs

| Item | Cost |
|---|---|
| Apple Developer Program | US$99 a year |
| Google Play developer account | US$25 one-off |
| Windows code signing | Artifact Signing for a UK company (check the price in the Azure calculator), or an OV certificate from a certificate authority |
| Domain names | Small |
| External penetration test and crypto review | Get quotes before the MVP ends |
| Legal review (codec licensing, terms, UK GDPR) | Get quotes |

### 8.4 Running cost estimate for the MVP

About five small VPS (API, database standby or monitoring, two relays) at the June 2026 Hetzner prices come to roughly €30 to €50 a month, plus backups. Cloudflare TURN is free until relay traffic passes 1,000 GB a month. Infrastructure will be a minor cost compared with development for a long time.

## 9. Development effort and cost

Person-month figures are estimates for an experienced team. The money figures use an assumed fully loaded cost of £10,000 per person-month. Replace it with your real rate.

### Route A: fork RustDesk

| Work | Person-months |
|---|---|
| Rebranding, own server deployment, build and signing pipelines | 4 to 6 |
| Security review and hardening of the existing design | 3 to 5 |
| Your own differentiating features | 5 to 13 |
| Total to branded beta | 12 to 24 (about £120k to £240k) |

You keep merging upstream changes for as long as the fork lives, and all your client and server changes must be published under AGPL-3.0.

### Route B: own core on reusable libraries

Suggested team: two Rust engineers for core, networking and media, one Windows specialist, one Apple platforms engineer (macOS and iOS), one Android engineer, one backend and DevOps engineer, plus part-time security and design input.

| Area | Person-months to MVP |
|---|---|
| Rust core: protocol, crypto, session, file transfer | 10 to 14 |
| Media pipeline and adaptive streaming | 10 to 14 |
| Windows host (service, capture, input, encoders, secure desktop) | 7 to 9 |
| macOS host and controller, iOS controller | 8 to 10 |
| Android controller | 3 to 4 |
| Flutter UI | 6 to 8 |
| Backend, infrastructure, CI, signing, updates | 6 to 8 |
| Testing, network emulation, security fixes | 4 to 6 |
| Total MVP | 54 to 73 (about £540k to £730k), 9 to 12 months with six people |

Phase 2 adds roughly 25 to 35 person-months.

## 10. MVP scope

In scope:

- Hosts: Windows and macOS.
- Controllers: Windows, macOS, Android and iOS.
- Attended sessions with a device ID and a one-time code (PAKE-protected).
- Direct P2P on LAN and WAN, TURN fallback including TLS on port 443.
- H.264 with hardware encoding and OpenH264 fallback, adaptive bitrate, frame rate and resolution, local cursor rendering, idle refinement.
- Mouse, keyboard, text clipboard.
- File transfer with resume and integrity checks.
- Remote screenshot.
- Automatic reconnection with session resumption.
- Accounts with MFA, device pairing and unattended access to your own devices with permission profiles.
- Session indicator, disconnect button, scam warnings, rate limits.
- Local and server audit logs.
- Signed installers and signed automatic updates.

Out of scope for the MVP: Android and iOS hosts, AV1, multi-monitor switching beyond the primary display, audio, session recording, organisations and SSO, web controller, Linux, privacy screen (blanking the host monitor).

## 11. Roadmap

### Phase 0: decisions and spikes (4 to 6 weeks)

- Decide route A or B (licence and business model).
- Spike: Windows host to macOS controller, capture to encode to WebRTC to decode to render, measured under emulated 256 kbit/s, 1 Mbit/s and lossy links. Compare `libwebrtc` and `str0m`.
- Spike: Flutter remote-view rendering latency using platform textures.
- Request Apple's Persistent Content Capture entitlement and test the permission behaviour on macOS 26.
- Check Google Play's Accessibility declaration for a remote-control use case.
- Write the threat model and protocol specification, and have them reviewed.

### Phase 1: MVP (6 to 9 months after phase 0)

Everything in section 10, ending with an external security review and a closed beta.

### Phase 2: wider platforms (4 to 6 months)

- Android host: view with per-session consent, control through Accessibility.
- AV1 low-bandwidth mode.
- Multi-monitor, audio, file and image clipboard.
- Organisations, roles, address book, SSO (OIDC).
- LAN-only mode with no internet.
- Browser controller using WebRTC.
- Self-hosted relays in more regions.

### Phase 3: enterprise and extras

- iOS view-only host through ReplayKit.
- Linux host and controller.
- On-premises server package for businesses that host their own.
- MDM deployment profiles for macOS and Windows.
- Session recording, chat, Wake-on-LAN, privacy screen.

## 12. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Scammers use the product, leading to store removals, antivirus flags and reputation damage | High | High | Anti-scam design from day one (section 6.6), abuse reporting, fast account bans |
| Antivirus false positives on Windows | High | Medium | Code signing, vendor submissions before each release, consistent publisher identity |
| macOS permission changes break unattended access | Medium | High | Apple entitlement, MDM guidance for businesses, test every macOS beta |
| Google Play rejects Accessibility use | Medium | Medium | Declare early, view-only Android mode as a fallback, enterprise distribution |
| Corporate networks block UDP or inspect TLS | High | Medium | TURN over TLS on 443, clear diagnostics in the app |
| Codec patent claims | Low to medium | High | OpenH264 binary, OS encoders, AV1, legal review |
| AGPL code copied into a proprietary code base | Medium if unmanaged | High | Clean-room rules, code review, licence scanning in CI |
| Flutter rendering adds latency | Medium | Medium | Native texture rendering, decided in the phase 0 spike |
| Signing key or build system compromise | Low | Very high | HSM or cloud signing, signed updates, restricted CI access |
| Relay costs grow in regions with expensive bandwidth | Medium | Medium | Prefer direct P2P, region-aware relay selection, providers with included traffic |
| Hiring: few engineers know Rust, real-time video and OS internals together | High | High | Hire the two core Rust engineers first, use contractors for platform specialisms |

Scaling notes: the rendezvous service scales horizontally once presence moves to a shared store. Relays scale by adding servers per region behind the API's relay selection. The database load is small (metadata only) and a single PostgreSQL primary with a replica will last a long time.

## 13. Decisions needed

1. Route: decided. Route B (proprietary, own core).
2. First market: decided. Consumers and small users, so the simplest possible connect flow and a free tier come first. Organisations and SSO stay in Phase 2.
3. Android host: decided. Phase 2, not the first release.
4. Budget and team: hire, contract, or a mix.

## Sources

- Apple screen recording prompts in macOS Sequoia: [MacRumors](https://www.macrumors.com/2024/08/15/macos-sequoia-screen-recording-app-permissions/), [9to5Mac](https://9to5mac.com/2024/08/14/macos-sequoia-screen-recording-prompt-monthly/), [TidBITS](https://tidbits.com/2024/08/19/apple-reduces-excessive-sequoia-permission-requests-shifts-to-monthly)
- Persistent Content Capture entitlement discussion: [MacRumors forums](https://forums.macrumors.com/threads/macos-sequoia-will-require-users-to-update-screen-recording-app-permissions-monthly.2433732/page-6)
- macOS 15 and 26 remote desktop permission model (vendor documentation): [N-able](https://documentation.n-able.com/takecontrol/userguide/Content/system-requirements/macOS-security-settings.htm)
- Android MediaProjection: [Android Developers](https://developer.android.com/media/grow/media-projection)
- Google Play Accessibility API policy: [Play Console Help](https://support.google.com/googleplay/android-developer/answer/10964491)
- Android developer verification: [Android Developers Blog](https://android-developers.googleblog.com/2026/03/android-developer-verification-rolling-out-to-all-developers.html), [Play Console Help](https://support.google.com/android-developer-console/answer/16561738)
- ReplayKit broadcast extension memory limit: [Apple Developer Forums](https://developer.apple.com/forums/thread/651367), [Twilio](https://github.com/twilio/video-quickstart-ios/blob/master/ReplayKitExample)
- Microsoft Artifact Signing eligibility: [Microsoft Learn](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options), [pricing](https://azure.microsoft.com/en-gb/pricing/details/artifact-signing/)
- RustDesk licence and server components: [rustdesk-server](https://github.com/rustdesk/rustdesk-server), [RustDesk self-host docs](https://rustdesk.com/docs/en/self-host/)
- OPAQUE: [RFC 9807](https://www.rfc-editor.org/info/rfc9807)
- str0m: [docs.rs](https://docs.rs/str0m)
- Chrome Remote Desktop AV1 encoder: [Chromium source](https://chromium.googlesource.com/chromium/src.git/+/main/remoting/codec/webrtc_video_encoder_av1.cc), AV1 real-time performance: [Chrome for Developers](https://developer.chrome.com/blog/av1)
- Cloudflare Realtime TURN pricing: [Cloudflare docs](https://developers.cloudflare.com/realtime/turn/faq/)
- Hetzner traffic and 2026 prices: [Hetzner docs](https://docs.hetzner.com/cloud/billing/faq/), [Hetzner price adjustment](https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/), [Tom's Hardware](https://www.tomshardware.com/tech-industry/hetzner-to-raise-prices-by-up-to-37-percent-from-april-1)
