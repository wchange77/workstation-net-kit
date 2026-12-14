# One desk, several devices

[中文操作指南](DEVICES.zh-CN.md)

**Try it without connecting anything:** from the repository root run `python -B tests/preview_widget.py --compare ward.local.html`. Open the new file, choose **Devices**, select Studio · 02 and rehearse cancelling or accepting a repair. Each view has its own example state. Use another output name next time.

## Link an existing peer

Keep configuration, recovery state and instance locks on the computer’s own local filesystem. A network share is suitable for distributing archives, not for sharing live profiles. Some SMB mounts do not provide the permissions, hard links or exclusion guarantees required here.

1. Install the same release independently on each computer using the [platform setup](../README.md). Do not clone a device's personal settings. A controller can view peers before setting up its own proxy.
2. Use an SSH alias for a workstation and account you administer. First check its host key out of band and confirm ordinary non-interactive access works. WNK does not enroll keys, search for hosts or open a new network service.
3. Click the cat to see your roster. **Connect** checks the installed WNK entry on each registered machine. Older lists using `local: true`, `linux` and `darwin` are read without rewriting the file or executing custom verification commands. For enrollment or pairing, choose **+** beside Devices or **Settings → Devices** in the same window. For the standalone browser, run `./bin/wnk widget --app --open-fleet` (Windows: `.\bin\wnk.cmd widget --app --open-fleet`).
4. **Add** a label, known SSH alias and target platform. Leave the ID empty for read-only access. A successful check saves the link locally. Repeat to add other computers. A new roster includes this computer automatically.

The POSIX bootstrap links `~/.local/bin/wnk`. The Windows bootstrap creates a directory junction from `.config\workstation-net-kit\cli` under the SSH user's default login directory to the installed repository's `bin`. This needs a local filesystem with junction support and Python 3. The installer does not change PATH or replace an existing entry. Confirm the helper is present after upgrading; custom SSH starting directories are not supported.

## Optional assistance

On the **target**, use **Devices → Allow help on this device → Enable access** or `wnk device enable`. Enter the displayed 12-digit ID when adding the device, or pair its read-only entry. The ID checks identity; it is **not a password**. Access relies on an existing trusted [SSH account and host keys](https://man.openbsd.org/ssh_config). The permission applies to that OS account, not a particular browser. Do not share the account. **Revoke access** or `wnk device disable` revokes WNK assistance. Re-enabling rotates the ID. This does not remove SSH access.

Each controller has its own roster. To manage in both directions, enroll each side. The [four-device example](../templates/fleet.example.json) is optional. Use the UI or create your own `fleet.json` beside `machine.json`. Override the controller path with `--fleet` or `WNK_FLEET`. Never overwrite an existing roster with the example. The web workflow never runs a custom verification command.

## Repair one workstation

Keep a working connection open. Select **Connect**. Each light corresponds to a device row. Choose it to see the last result, and use History for pass counts. Partial reports are not an all-clear. Use **Repair** for a single eligible fault. When several are eligible, select the device by name before clicking **Repair**. Review the target and planned change in place before confirming. Cancelling or hiding before confirmation makes no change. Hiding after submission does not undo it. A ticket expires after 60 seconds, is single-use, and cannot be transferred to another device or fault.

- If the only blocker is a stopped local proxy and configuration checks agree, start an **existing, stopped** service only: Linux user `mihomo.service`, loaded macOS GUI agent `homebrew.mxcl.mihomo` or Windows service `mihomo`. Bootstrap does not install these services. No restart, elevation or automatic installation.
- On macOS and Windows, restore this version's checked local recovery snapshot if a pending change expired or an earlier rollback failed. This can restore system proxy and browser settings. An active confirmation window is never approved or interrupted.
- Offline, unpaired or unknown devices, unrecognized services, incomplete/legacy snapshots and other faults require local attention. Follow the specific guidance in the panel.

A successful operation requires fresh local checks. It does not prove public egress; that is a separate, explicit check. If the response is lost, recheck instead of repeating the operation. Use `wnk device status` for a local summary or `wnk fleet --progress` for a local-first report.
