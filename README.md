# J5 Custom Kernel

Experimental kernel development for Samsung Galaxy J5 2015 (SM-J500M, j5lte, MSM8916, ARMv7), initially targeting Android 7.1.2.

## Baseline v0.1

Build the unmodified Galaxy-MSM8916 kernel from the `cm-14.1` branch (Linux 3.10.108) with GCC 4.9, using the upstream J5 LTE variant and SELinux configuration. Record the exact source/toolchain revisions and build configuration. No overclock, voltage changes, or KGSL patches at this stage.

Upstream: https://github.com/Galaxy-MSM8916/android_kernel_samsung_msm8916/tree/cm-14.1

The initial CI artifacts are raw kernel and device tree build outputs, not flashable boot images. Compatibility with the existing Resurrection Remix ROM is unverified. Never upload personal TWRP backups, EFS, or original boot images containing private data to this repository.

Future work: reproduce and fix KGSL hangs, evaluate memory management, optional hardware tuning with thermal protection, and reversible gaming profiles. Keep each change independently testable.
