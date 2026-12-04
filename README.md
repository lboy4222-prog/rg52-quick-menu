# RG52 Mini Quick Menu

A SteamOS-inspired extension to the dArkOS EmulationStation frontend for the RG52 Mini. **Start** opens the stock menu; **hold Home** opens the add-on Quick Menu. It includes the known-good menu, supported next-launch performance settings, per-game profiles, controls, diagnostics and power UI. The later experimental Tools allocation change is not included.

This is a source-only release, not an installer or a firmware image. Some library styling is conditional on an independently installed compatible theme. The screenshot-ready theme itself is deliberately not shipped. See [third-party notices](THIRD_PARTY_NOTICES.md).

## Build

Use an ARM64 Linux host with Docker, a CA bundle at `/etc/ssl/certs/ca-certificates.crt`, and network access to the pinned source and Debian snapshot. Obtain the matching `mali.tar.gz` board-support archive from your own dArkOS distribution source. The builder verifies the exact expected Git blob hash before extracting the link-time library; it never includes that library in its output.

```sh
bash build/build-rg52.sh /path/to/mali.tar.gz ./rg52-build-output
```

The build stages the pinned frontend patches and runs the source tests. Outputs include the candidate executable, helpers, service definition and checksums. The original baseline passed ARM64 CI. The source-only build recipe has not been revalidated end-to-end. For your own port, verify the target ABI and firmware hooks, stage the frontend and helpers together, retain stock files and a rollback path, and test on a spare card first. The project does not install or switch anything automatically.

## Run source-only tests

```sh
PYTHONPATH=profiles python3 -m unittest discover -s profiles
PYTHONPATH=profiles python3 -m unittest discover -s sidebar-performance/tests
```
