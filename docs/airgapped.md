# Air-gapped installation

Semantic Forge installs as a Cloudera AMP with **no network access at all**. You build one
release archive on a connected machine. It contains the AMP project, the prebuilt UI with
bundled fonts, and every Python package for the Workbench runtime. Inside the air gap the AMP
finds the packages itself, verifies them and installs with `--no-index`. Nothing needs to be set.

At run time nothing is downloaded. There are no CDNs, telemetry or model downloads, and LinkML
schemas resolve locally. The demo data is generated locally. AI features are optional: without an
inference endpoint, discovery profiling, review, publishing, Ask (deterministic planner), agents and
governance all still work.

## 1. Build the release (connected machine, once per version)

You need Linux x86_64, Python **3.11** (the same minor version as the Workbench runtime), `git` and `zip`.

```sh
git clone <this repository> && cd semantic-forge
PYTHON=python3.11 offline/make_release.sh
```

Output in `dist/`:

| File | Use |
|---|---|
| `semantic-forge-<v>-airgap.tar.gz` / `.zip` | the complete AMP project with its wheelhouse (about 65 MB) |
| `wheelhouse-<v>.zip` | the packages alone, for projects that already have the code |
| `semantic-forge-<v>-airgap.sha256` | checksums for the transfer |

Before the archive is written, the script checks that every pinned package has a wheel for the runtime.
Inside the archive, `SHA256SUMS.release` covers every file and `RELEASE.json` records the version, commit and build Python.

Transfer the archive and the `.sha256` file through your approved channel, then check them on the other side with
`sha256sum -c semantic-forge-<v>-airgap.sha256`.

## 2. Install in Workbench: pick one path

### A. Internal Git server (recommended: fully automatic AMP)

```sh
tar -xzf semantic-forge-<v>-airgap.tar.gz && cd semantic-forge-<v>-airgap
git init -b main && git add -A && git commit -m "Semantic Forge <v> air-gap release"
git remote add origin https://git.internal.example/data/semantic-forge.git && git push -u origin main
```

The release's `.gitignore` keeps `wheelhouse/` tracked. In Workbench:

1. Choose **New Project → AMPs**, or **Git** with the AMP option.
2. Use the internal URL and choose the **Python 3.11 JupyterLab Standard** runtime.
3. The AMP's single setup job runs by itself, and **Semantic Forge** appears under Applications.

Administrators can also add the internal URL to the AMP catalog, so every team can deploy it with one click.

### B. Upload (no Git server)

1. Create a blank project with the **Python 3.11** runtime and upload the archive.
2. Open a session terminal and run:

   ```sh
   tar -xzf semantic-forge-<v>-airgap.tar.gz --strip-components=1   # or: unzip …zip, then move the files up one level
   python amp/setup_all.py
   ```

`setup_all.py` runs the same AMP steps. It then creates (or restarts) the application through the Workbench API.
If the API is not available, it prints the exact settings to create the application by hand.

### C. The project already exists (updating packages only)

Upload `wheelhouse-<v>.zip` into the project root and rerun the *Set up Semantic Forge* job. The archive is extracted to `wheelhouse/` automatically.

## 3. Configure for production

1. In **Project Settings → Advanced → Environment Variables**, set the enterprise settings:
   - `SF_MODE=enterprise`
   - `SF_AUTH_MODE`
   - `SF_SECRET_KEY`
   - `SF_ADMIN_USERS`

   See the [deployment guide](deployment.md#enterprise-checklist).
2. Restart the application, then complete the rest in the UI under **Admin**:
   - Impala (in CDW, set the host from the warehouse's JDBC URL);
   - Atlas (optional);
   - an internal inference endpoint (optional);
   - your enterprise **CA bundle** under TLS and trust.

   Use each section's **Test connection** button.

## Package source rules (all automatic)

The setup job picks the first of these that exists:

1. `SF_PIP_FIND_LINKS`: a wheel folder or a `.zip`/`.tar.gz` of one, anywhere (for example a shared mount).
2. `wheelhouse/` in the project, or an uploaded `wheelhouse*.zip` / `wheelhouse*.tar.gz` in the project root.
3. An internal mirror, from `PIP_INDEX_URL` or `pip.conf` (Artifactory, Nexus).
4. pypi.org, if reachable.

With a wheelhouse, step 0 also verifies every checksum. It checks that each pinned package has a wheel that installs
on *this* runtime's Python and platform, and fails early with the exact package name instead of letting pip time out.
Step 1 skips the install when the dependencies have not changed since the last run. To force a reinstall, set `SF_FORCE_REINSTALL=true`.

## Troubleshooting

| Message from the AMP job | Cause and fix |
|---|---|
| `no way to install Python packages` | The project has no wheelhouse and there is no mirror. Use the release archive, or upload `wheelhouse-<v>.zip` to the project root. |
| `… does not match its checksum` | The transfer is incomplete or corrupted. Copy the archive again and check it with the `.sha256` file. |
| `… is there but not for this runtime (Python 3.x …)` | The wheelhouse was built with a different Python. Rebuild with `PYTHON=python3.11`, or choose the Python 3.11 runtime. |
| `Python 3.11 is required` | The project uses an older runtime. Choose **Python 3.11 JupyterLab Standard**. |
| `the configured package mirror … is not reachable` | `PIP_INDEX_URL` is set but blocked from sessions. Fix the network policy, or remove the variable to use the bundled wheelhouse. |

## What has been verified

- The release archive was installed in a Linux network namespace with **no network**, on Python 3.11, through the real AMP scripts:
  - step 0 found and verified the bundled wheelhouse with no settings;
  - steps 1 and 2 installed and initialized the app, and the application answered `/api/ready`;
  - a rerun skipped the install;
  - a corrupted wheel and a missing wheel were both stopped in step 0 with the package name.

  The full log is in the [test report](test-report.md#air-gap-release).
- **Not verified yet (🧪):**
  - an AMP import from a real internal Git server;
  - `setup_all.py`'s Workbench API call (its manual fallback always prints);
  - an install on a real air-gapped Workbench.
