# Third-party code in this folder

`core/` is a copy of the `core` module of **arman-vpn-client**
(<https://github.com/armanlife/arman-vpn-client>, by armanlife), licensed **GPL-3.0**
(see `core/LICENSE`). It is the unofficial Firefox VPN client core that 8 VPN runs as `libfxcore.so`.

What was changed here:
- `core/cmd/fxcore/` is 8 VPN's own runner (not part of upstream).
- Tests, `cmd/arman-vpn-core`, `cmd/arman-vpn-tun`, `mobile/`, `tools/`, `scripts/` and docs were left out;
  `internal/` and `go.mod` / `go.sum` are unchanged.
- The Go module path stays `github.com/armanlife/arman-vpn-client/core` so the imports keep working.

To update it, replace `core/internal`, `core/go.mod` and `core/go.sum` with the new upstream files
and build once to check that `core/cmd/fxcore/main.go` still compiles.
