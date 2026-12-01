# Ansible playbook

`site.yml` sets up a Windows 11 radar PC remotely. It runs the same `setup\Setup-RadarPC.ps1` that `Setup.cmd` runs by hand, so both paths give the same result.

## What it does

1. Checks that the target is Windows 11.
2. Copies this repository to `C:\mmwave-imaging-system`. If `radar_repo_url` is set, it clones from Git instead.
3. Installs Python 3.11 (64-bit, all users, with Tcl/Tk) from python.org, if it is not already there.
4. Runs `Setup-RadarPC.ps1 -Unattended`. This creates the venv and packages, installs the FTDI driver, sets up the radar Ethernet and firewall rule, and writes the config.
5. Runs the read-only readiness check and prints the report.

What it does not do:

- **Install mmWave Studio or the MATLAB Runtime.** Their installers are interactive and need a TI account and license acceptance at the PC. Do that once: put the installers in `installers\` on the PC and run `Setup.cmd`. The playbook tells you if they are missing.
- **Configure WinRM.** WinRM must already be set up (HTTPS) by whoever manages the PC. The playbook does not change any remoting or security settings to reach the PC.
- **Start the radar.** The demo itself is run at the PC with `scripts\Start-Demo.ps1`. mmWave Studio is a desktop GUI and does not run properly in a WinRM session.

## Control node

Ansible does not run natively on Windows. Use Linux, macOS, or WSL (Ubuntu) on any machine that can reach the radar PC's management address (Wi-Fi or LAN, not the 192.168.33.x radar link).

```bash
python3 -m pip install ansible-core pywinrm
ansible-galaxy collection install -r requirements.yml
cp inventory.example.yml inventory.yml     # then edit the host and user
```

Keep certificate validation on, and pass the password with `--ask-pass` or Ansible Vault. Never write it into the inventory.

## Running

```bash
ansible-playbook -i inventory.yml site.yml --syntax-check
ansible-playbook -i inventory.yml site.yml --ask-pass                  # full setup + check
ansible-playbook -i inventory.yml site.yml --ask-pass --tags check     # readiness check only
```

## Variables

| Variable | Default | Meaning |
|---|---|---|
| `radar_repo_dir` | `C:\mmwave-imaging-system` | Install folder on the PC |
| `radar_repo_url` | empty | Git URL to clone. Empty means copy from the control node. |
| `radar_repo_version` | `main` | Branch or tag when cloning |
| `radar_install_python` | `true` | Install Python 3.11 from python.org |
| `radar_configure_network` | `true` | Set 192.168.33.30 on the radar adapter and add the firewall rule |
| `radar_adapter_name` | empty | Radar adapter name; needed if the PC has several wired ports |
| `radar_require_ready` | `false` | Fail the play unless every readiness check passes |

Example:

```bash
ansible-playbook -i inventory.yml site.yml --ask-pass -e radar_adapter_name="Ethernet 2" -e radar_require_ready=true
```

## Notes

- Setting the radar address over WinRM is safe only if WinRM does not run over that same port. The setup refuses adapters that have a default gateway, and the radar port should never have one.
- Installing Python with the playbook accepts the python.org installer's defaults. Running `Setup.cmd` by hand instead lets you see every installer.
- Validation so far: the YAML was parsed and the setup script was tested directly on Windows. The playbook has not been run against a live WinRM host yet.
