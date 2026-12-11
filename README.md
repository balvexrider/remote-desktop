# Remote desktop

A remote desktop application for Windows, macOS, Android and iOS that works over local networks and the internet, and stays usable on slow connections. The first release is aimed at consumers and small users.

The project is at the start of Phase 1 (repository and engineering infrastructure). There is no product code yet.

## Documents

- [Feasibility study](docs/feasibility-study.md): platforms, technology choices, security, costs and roadmap. Route B was chosen: a proprietary core in Rust with a Flutter interface and WebRTC transport, built on permissively licensed libraries.
- [Development guide](docs/development-guide.md): the phases, steps, reviews and quality gates every change follows. Read it before contributing.

## Spikes

- [Streaming spike](spikes/stream-spike/README.md): macOS screen capture, H.264 encoding and WebRTC streaming measured on emulated links from LAN down to 256 kbit/s. Throwaway code kept for its measurements.

## Licence

Proprietary. See [LICENSE](LICENSE). Dependencies under GPL, AGPL, LGPL, SSPL or any other licence that would force the product's source open are banned, and no code may be copied from RustDesk or any other copyleft project (development guide, section 2.5).
