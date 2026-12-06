# fxcore

A tiny runner for the Firefox VPN core. The source of the core is vendored in `core/`
(see `NOTICE.md`), so the GitHub workflow builds it from this repository and needs no other one.
The runner is `core/cmd/fxcore/main.go`; the workflow builds it for Android as `libfxcore.so`.

The app starts it like the other cores:

```
libfxcore.so -data-dir <files>/firefox -listen 127.0.0.1:1819 -country fastest -transport h2
```

It prints `FXCORE_READY <host:port>` when its private API is up. The API is protected by the
token in `<data-dir>/local-api.token` (header `X-Local-Token`). It stops on SIGTERM or when
its standard input closes.
