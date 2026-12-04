# Third-party notices and excluded inputs

- EmulationStation-FCAMOD is fetched from the pinned upstream commit by the build recipe. Patched files remain subject to their upstream notices. The checkout's license notice is included in `LICENSES/EmulationStation-MIT.txt`. Original upstream copyright and license headers are retained.
- Upstream's pinned pugixml submodule and the libgo2 audio interface are build inputs fetched from their original projects. The archive here contains neither upstream checkout. Audit the corresponding upstream notices before distributing a binary.
- The original dArkOS Mali BSP archive and the device runtime are user-supplied. Neither is included or mirrored here. See the [dArkOS license overview](https://github.com/bmdhacks/dArkOS_rg52mini/blob/9f84f7c381a0529cf042817d7e4203641861240a/LICENSES.md).
- The third-party base theme, derived theme assets, fonts, game artwork, games, firmware, and built executables are not included. The frontend retains the upstream/default font fallback when the optional custom font is absent.
- Original add-on code is licensed under [MIT](LICENSE). That license does not replace upstream license notices or apply to excluded third-party inputs.
