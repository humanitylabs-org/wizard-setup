# Wizard Setup

The WizardOS first-run setup ("onboarding"): name your Wizard, pick a brain, private AI, bring what your old AI
knows, the phone, the first job. One aiohttp server (`server.py`) and its page (`static/`), plus the backup front door
(`backup_frontdoor.py`) and the brain helper it runs inside the agent (`hermes_brain.py`).

It used to live in the Try Wizard Mac app (try-wizard `next/guest/overlay/opt/wizard/setup`, history kept here), so every
onboarding fix needed a Mac release and never reached other boxes. Now WizardOS owns it:

- **Pinned in the WizardOS release** as `components.wizard-setup` (humanitylabs-org/wizard-os `releases/<version>.json`),
  the same way as the Troubleshooter host tooling.
- **Installed and updated by WizardOS**: `wam setup-page` (humanitylabs-org/wizard-app-manager, run by every install and
  update) fetches exactly the pinned commit, copies it to `~/.local/share/wizard-setup/<commit>/`, writes
  `wizard-setup.json` (repo, commit, release) beside `server.py` and then swaps the `current` link to it.
- **Run** on a Mac VM by the guest's `wizard-setup.service` (`/opt/wizard/bin/wizard-setup-start`, from the Mac disk),
  which starts `~/.local/share/wizard-setup/current/server.py`, and the copy an older disk carried
  (`/opt/wizard/setup`) only when WizardOS has not installed one yet. Other boxes get the files, versioned, and run
  nothing yet (their first run is Wizard UX's Welcome).
- **Updates never break a Wizard mid-setup**: a running server notices that `current` moved and hands over (exits,
  systemd starts the new copy) only when setup is done or idle (no change for 5 minutes, no sign-in in flight). All
  state is in `/var/lib/wizard/setup.json`, so the new copy carries on.

Which copy answers: `GET /api/version` (and `source` in `/api/state`, header `X-Wizard-Setup: <commit>`);
`"from": "wizardos"` is a WizardOS-installed copy, `"from": "disk"` the copy an older Mac disk carried.

## Tests

    python3 -m pip install -r tests/requirements.txt
    cd tests && for t in test_*.py; do python3 "$t"; done

In-process (aiohttp test client) against temporary folders; no VM or live Wizard.
