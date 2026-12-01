# Changelog

## [2.0.6] - 2026-12-01

### Fixed
- **The installer failed on a clean host** ([#109](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/109)): the only `mkdir` of `/usr/local/bin/lxc_autoscale` was the one of its `backends/` subdirectory, removed with the REST backend in 2.0.4 ([#98](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/98)). The first download failed and nothing was installed. Hosts that already had the directory were not affected.
- **The uninstaller did not run** ([#109](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/109)): a syntax error, present in every tagged release. Once fixed, it would also have deleted the backup of the configuration it had just made, and killed any process whose command line contained `lxc_autoscale`. The configuration is now kept in `/var/backups/lxc_autoscale/`, and the service is stopped before any process is killed.
- **`lxc_autoscale_autoconf.sh` did not work as `curl | bash`** ([#109](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/109)): it read its own source as the answers to its questions. It asks on the terminal, and stops without one before writing anything. It also wrote a null entry when no container was ignored, called `sudo`, which Proxmox VE does not ship, and overwrote the configuration without a copy.
- **The documentation still offered the REST backend** ([#110](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/110)), which has been refused at startup since 2.0.5, and listed Proxmox VE 7.x, whose Python the daemon does not start on.

### Tests
- `install.sh`, `uninstall.sh` and `lxc_autoscale_autoconf.sh` are run, with bash and as `curl | bash` runs them, on a temporary host with stubbed system commands. They had no tests.
- The guides are compared with the code and with each other.

## [2.0.3] - 2026-09-07

### Fixed
- **Shared memory was discounted as reclaimable cache, and the daemon shrank containers into the OOM killer** ([#52](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/pull/52) introduced this): the page-cache exclusion added in 2.0.2 subtracts the `file` key of `memory.stat`, but on cgroup v2 `file` includes `shmem` (tmpfs, `/dev/shm`, shm segments), and shared memory is swap-backed, so on a container with no swap the kernel cannot reclaim it at all. Measured on Proxmox VE 9.1 with a 512 MB container holding 200 MB in `/dev/shm`: the cgroup reported 39.9% in use and the daemon reported **0.41%**, then shrank the container to its 256 MB floor, after which a further 60 MB request produced `oom_kill 1` while the daemon still reported 0.79%. It could not recover, because by its own measurement there was nothing to relieve. Only the genuinely reclaimable part, `file` minus `shmem` (`total_cache` minus `total_shmem` on cgroup v1), is now subtracted. This makes the reported figure differ from the Proxmox UI for shmem-heavy containers, because the UI subtracts the file total whole; the difference is deliberate, since this number decides whether to take memory away. Affects every release from 2.0.2. Workloads with tmpfs are not exotic: `/run` is tmpfs in every systemd container, and PostgreSQL's shared buffers are shared memory.

- **Explicit `cpu_pinning` ranges were written to the container config without being checked** ([#78](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/issues/78)): `_CPU_RANGE_RE` is a syntax check, so on a 32-CPU host `31-0` (reversed), `0-999` (past the end of the host), `99` (a CPU that does not exist) and `0,0,0,0` were all written verbatim into `/etc/pve/lxc/<ctid>.conf`. The kernel refuses a malformed or out-of-range cpuset, LXC then cannot set up the cgroup, and the container does not start, so a typo in one tier's configuration took a container down rather than leaving it unpinned. Ranges are now checked against the online CPU set from `/sys/devices/system/cpu/online` and refused with a message naming what the host has; a reversed range is refused even when the topology probe failed and there is nothing to check membership against, because it is wrong on any host. Values are also stored canonically, so `4,2,0` becomes `0,2,4` and `0,0,0,0` becomes `0`. The pattern now ends in `\Z` rather than `$`, which also matched before a trailing newline.

- **CPU core pinning silently did nothing, on every host of every vendor** ([#75](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/issues/75)): `p-cores` and `e-cores` were resolved from `/sys/devices/system/cpu/cpu*/topology/core_type`, an attribute that does not exist. `drivers/base/topology.c` is the only file that creates `cpuN/topology/`, it installs one attribute group wholesale, and `core_type` is in neither of its two arrays; it is absent at every tag checked from v3.16 to v6.17 and appears in none of the three ABI documents. So the read returned nothing on every machine of every vendor, not only on AMD, and hybrid Intel was affected too: reproduced on an i9-12900 running kernel 7.0.14-11-pve, where `p-cores` wrote `0-23`. With no `core_type` files to read, the detector classified every CPU as a P-core, so `cpu_pinning: p-cores` wrote `lxc.cgroup2.cpuset.cpus: 0-31` into the container config — a pin to every core, which is no pin at all — while `cpu_pinning: e-cores` resolved to nothing and was skipped without a single log line. The detection shell loop also exited non-zero whenever its glob matched no files, so every non-hybrid host logged a spurious `Command failed (rc=1)` on each scaling cycle. Reproduced on an AMD Ryzen AI MAX+ 395 running kernel 7.1.9, where `core_type` is absent and the old resolver returned `0-31` for `p-cores` and `None` for `e-cores`. P and E cores are now read from the perf PMU interface the kernel does create on hybrid parts, `/sys/devices/cpu_core/cpus` and `/sys/devices/cpu_atom/cpus` (`arch/x86/events/intel/core.c`), whose presence is itself the hybrid signal. A tier that asks for a hybrid group on a host that reports none now logs a warning naming the groups that host does have, and does not write a pin. Note that it does not remove one either: a cpuset already present in the container config, including a `0-31` written by an earlier version of this bug, stays until a resolvable `cpu_pinning` value replaces it or you delete the line by hand. Deleting an operator's cpuset because their config has a typo seemed worse than leaving it and saying so.
- **`min_instances` was documented but silently ignored** ([#71](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/issues/71)): the guide documented `min_instances` and used it in its example, while the code read `min_containers` and the model accepted unknown keys, so a group configured per the documentation had a floor of 1 instead of the value set. `min_instances` is now canonical, matching `max_instances`; `min_containers` keeps working as a deprecated alias and logs a warning; the two disagreeing is a config error rather than a coin flip. `min_instances` is also validated against `max_instances`. Unknown keys in a horizontal group are now reported at load instead of being swallowed, which is how the original mismatch stayed invisible.
- **Horizontal scaling handed the same static IP to every clone** ([#70](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/issues/70)): the filter that was meant to skip addresses already in use compared IP strings against the list of integer container ids, so it never excluded anything and every clone received `static_ip_range[0]`. Addresses in use are now read from the live `net0` of each group member. The address is also chosen before the clone rather than after, so an exhausted range skips the scale-out instead of leaving behind a clone that could not be configured. Entries in `static_ip_range` may now carry their own prefix; bare addresses keep the documented `/24` default.

### Added
- **`l3:N` and `numa:N` CPU pinning groups**, available on any CPU vendor. `l3:N` is one L3 cache domain, which on AMD is a CCD/CCX; confining a container to one keeps its working set in a single L3 rather than paying Infinity Fabric latency each time a thread lands on the other side of the package. `numa:N` is one NUMA node addressed by its kernel node id, for multi-socket hosts and for EPYC in NPS2/NPS4. Both are derived from generic sysfs (`cache/index3/shared_cpu_list` and `node*/cpulist`), so they need no vendor-specific support. L3 domains are numbered from the lowest CPU id upward. A NUMA node with no CPUs, such as a CXL or persistent-memory node, is not offered as a group, since an empty cpuset would have been dropped silently by the caller.
- **`all` now means every online CPU**, read from `/sys/devices/system/cpu/online` rather than counted with `nproc`. `nproc` reports the daemon's own affinity mask, so a unit with `CPUAffinity=` or a daemon inside a cpuset saw both the wrong count and the wrong CPU ids, and disagreed with the `l3:N` and `numa:N` groups read from sysfs on the same host.
- **The detected CPU groups are logged once** at first use, including the size of each L3 domain, which is how you tell which CCD carries the extra cache on a Ryzen X3D part. Topology detection is now a single host probe instead of two commands, which matters under `use_remote_proxmox` where each command is an SSH round trip.

### Security
- **Documentation toolchain**: cleared all 8 open Dependabot alerts in `docs/`. postcss moved to 8.5.26 and vite to 6.4.3 through `overrides`, which also pulls esbuild out of the vulnerable range. All three advisories concern the local dev server, not the static site that is deployed, but there is no reason to keep them. VitePress stays on 1.6.4, the current stable release; forcing vite 8 or esbuild 0.28 breaks the build.

### Changed
- **paramiko range widened** to `>=2.11.0,<6.0`. Version 5.0 removes SHA-1 RSA signatures and SHA-1 key exchange; modern Proxmox hosts are unaffected, and the lower bound is unchanged so anyone talking to a legacy SSH server can still pin `<5.0`. The full test suite passes against paramiko 5.0.0, and every paramiko symbol used in `ssh.py` was verified to still exist.
- **Requirements consolidated**: the daemon dependencies are declared once in `lxc_autoscale/requirements.txt`, which is also what the Docker image installs. The root `requirements.txt` includes it and adds only the web UI extras. This is what was generating two Dependabot pull requests for every dependency.
- **Docker base image** moved from `python:3.12-slim` to `python:3.14-slim`.
- Dependabot uses `versioning-strategy: widen` for pip, so it stops proposing a higher lower bound every week for ranges that are permissive on purpose.

### CI
- New `Docker` workflow builds the image and checks that the daemon imports inside it. The image was never built in CI, so a broken Dockerfile or a base image without wheels for our dependencies would only have surfaced at run time.
- GitHub Actions updated: checkout v7, setup-python v7, setup-node v7, cache v6, configure-pages v6, upload-pages-artifact v5, deploy-pages v5.
- The VitePress workflow keys its npm cache on `package-lock.json` instead of `package.json`.

## [2.0.2] - 2026-08-13

### Fixed
- **Page cache no longer counts as used memory** ([#51](https://github.com/fabriziosalmi/proxmox-lxc-autoscale/issues/51)): raw cgroup counters (`memory.current` / `memory.usage_in_bytes`) include reclaimable file cache, so containers doing any I/O reported near-100% usage and were never scaled down, and were sometimes scaled up right after a manual downscale. Usage now subtracts the page cache (`memory.stat` `file` on cgroup v2, `total_cache` on v1), matching the figure shown in the Proxmox UI. Set `memory_exclude_cache: false` to restore the old accounting.
- **Installer no longer produces a broken installation**: `install.sh` downloaded 9 of the 13 modules of the package. `state.py`, `ssh.py`, `errors.py`, `boost.py` and the whole `backends/` package were missing, so a fresh install failed at startup on `from state import get_state_cache`. All modules are installed now, downloads use `curl --fail` so an HTTP error aborts the install instead of writing an error page into a `.py` file, and the result is checked with `py_compile` before the service is started.
- **Installer dependencies**: `python3-yaml` and `python3-pydantic` were never installed, and Debian 12 ships pydantic 1.x, which the config models reject. Both are installed now, with a pip fallback when the distribution does not provide pydantic 2.
- **Version string**: `__version__` was left at `2.0.0` through the 2.0.1 release.

### Changed
- `install.sh` honours `LXC_AUTOSCALE_REF` to install from a specific tag or branch instead of `main`.

### CI
- Removed the Codeflash workflow and its `pyproject.toml` configuration. It was unused and failed on every pull request touching `lxc_autoscale/`.

## [2.0.0] - 2026-04-01

### Architecture
- **Async migration**: entire daemon now runs on `asyncio` event loop. `subprocess.check_output` replaced with `asyncio.create_subprocess_exec`, `time.sleep` replaced with `asyncio.sleep`, `ThreadPoolExecutor` replaced with `asyncio.gather`
- **Pydantic configuration**: all config validated via Pydantic v2 models (`DefaultsConfig`, `TierConfig`, `SSHConfig`, `ProxmoxAPIConfig`) with type safety and threshold validation. Fully backward-compatible with existing YAML files
- **Backend abstraction**: new `ProxmoxBackend` ABC with two implementations:
  - `CLIBackend` (default) — wraps `pct` commands, local or remote via SSH
  - `RESTBackend` — uses Proxmox REST API via `proxmoxer` (optional dependency)
- **SSH connection pool**: `AsyncSSHPool` replaces the global `ssh_client` singleton. Thread-safe, auto-recovers stale connections, supports concurrent operations

### Security
- **SSH MITM fix**: `paramiko.AutoAddPolicy()` removed from default code path. SSH now defaults to `RejectPolicy`. Users must explicitly opt-in to `auto` (deprecated with loud warning)
- **entrypoint.sh hardened**: `StrictHostKeyChecking=no` removed. Requires `known_hosts` file (auto-generated via `ssh-keyscan` on first boot). Password passed via `SSHPASS` env var instead of `-p` on command line
- **Command injection eliminated**: CPU pinning uses native Python file I/O for local operations instead of `sh -c` with f-string interpolation
- **Secret masking in logs**: `SecretMaskingFilter` on root logger redacts passwords, tokens, Bearer headers, and long hex/base64 strings from all log output
- **`${ENV_VAR}` expansion in YAML**: config values support `${VAR}` and `${VAR:-default}` syntax for secrets injection without storing plaintext
- **SSH auto policy deprecated**: loud `SECURITY WARNING` logged when `ssh_host_key_policy: auto` is configured
- **Non-root Docker user**: `autoscale` user created in Dockerfile. Set `LXC_RUN_AS_ROOT=false` for API-only deployments

### Performance
- **Zero-sleep CPU measurement**: first poll cycle stores raw cgroup sample without blocking. Delta computed on second cycle — eliminates 2s `sleep` per container
- **Cgroup memory reading**: memory usage read from host-side cgroup (`memory.current`/`memory.max`) like CPU, avoiding slow `pct exec` into containers
- **Core count cache**: core counts from `pct config` cached in-memory, not re-queried for CPU percentage calculation
- **Backup dedup**: `backup_container_settings` skips file writes when settings are unchanged since last write
- **CPU pinning cache**: pinning state tracked in-memory, `cat`/`sed` on config file only executed on actual change
- **Fire-and-forget notifications**: `send_notification_async` dispatches HTTP/SMTP in background thread via `asyncio.to_thread`, never blocking the scaling loop
- **Shared HTTP session**: `requests.Session` with connection pooling reused across Gotify and Uptime Kuma notifiers
- **Notification backoff**: consecutive failures suppress a notifier after 3 failures, retry after 10 cycles
- **JSON log rotation**: 10MB size limit with 3 backup files, persistent line-buffered file handle
- **Buffered JSON log**: single persistent file handle instead of `open()`/`close()` per event

### Error Handling
- All 16 bare `except Exception` blocks replaced with specific exception types (`OSError`, `ValueError`, `subprocess.CalledProcessError`, `smtplib.SMTPException`, `requests.RequestException`)

### Testing
- **187 tests** (was 6), all passing
- **57% coverage** overall, core modules 70-98%
- New test files: `test_config.py`, `test_scaling.py`, `test_backends.py`, `test_hardening.py`, `test_lxc_utils.py`, `test_notification.py`, `test_logging_setup.py`, `test_scaling_manager.py`, `test_resource_manager.py`

### Dependencies
- Added: `pydantic>=2.0` (required)
- Optional: `proxmoxer>=2.0` (for REST API backend)

### Breaking Changes
- Python 3.9+ required (was implicit, now enforced via `zoneinfo` import)
- SSH default policy changed from `auto` (accept all) to `reject` (verify host keys)
- Existing Docker deployments using `StrictHostKeyChecking=no` must provide a `known_hosts` file

## [1.2.0] - Previous release

- Host-side cgroup CPU measurement
- CPU core pinning for Intel hybrid CPUs
- Per-container locking
- Container ID validation (command injection fix)
