# Linux service examples

These files use example service accounts and install paths. Create dedicated
unprivileged accounts, adapt `User`, `WorkingDirectory` and `ExecStart`, and
prepare the appropriate venv. Make source code readable and give each service
write access only to its private runtime state. The ad controller uses distinct
HyperHDR and receiver token files. For optional MPD, OpenClaw, or local audio
integrations, run under an account authorized for those services. The templates
do not use sudo to enter another user's session.

After a successful foreground test, install the chosen unit under
`/etc/systemd/system/`, reload systemd and enable that unit. Inspect the
journal after starting and verify the expected listeners from the local host.
