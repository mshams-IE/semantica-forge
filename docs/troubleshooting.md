# Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Application exits with "Semantic Forge refused to start" | Enterprise mode with an insecure setting. The message lists each problem (auth mode, `SF_SECRET_KEY`, `SF_ADMIN_USERS`, proxy or JWT settings). |
| `/api/ready` returns 503 | Read `checks` and `problems` in the response. A Helios configuration error is also shown in **Admin and settings → Diagnostics**. |
| "TLS verification failed" in a connection test | Add the enterprise CA bundle (PEM file in the project) under **TLS and trust**, then restart the application. |
| Impala test: "Query ran as 'svc_user', not 'alice'" | Impersonation is not in effect. Set Caller identity to `impersonate` and grant the workload user Impala delegation rights for that user. Enterprise mode refuses user queries until the test passes. |
| Impala test: "Impersonation failed" | The workload user is not allowed to `doAs` this user. Update the Impala `authorized_proxy_user_config`. |
| LLM test: endpoint reachable but "does not list model" | The model name does not match the endpoint's `/models` list. Copy the exact id. |
| Secret fields are disabled | `SF_SECRET_KEY` is not set (enterprise mode). Set it on the project and restart. |
| "Secret … cannot be decrypted" in the log | `SF_SECRET_KEY` changed. Re-enter the UI-managed secrets. |
| A setting cannot be edited (lock icon) | It comes from the environment or `helios.toml`. Change it there. |
| Demo questions about "the last 7 days" return nothing | Demo timestamps are anchored to the install date. Run `semantic-forge install-demo refinery --rebuild`. |

## Who am I?

`GET /api/me` returns the user name, roles and the authentication method the application
resolved. Use it once after enabling `proxy_header` to confirm the header your Workbench
version or gateway sends.

## `NameError: name '__file__' is not defined` in an AMP job

Workbench runs job and application scripts in an interactive kernel, where `__file__` does not exist. The AMP scripts handle this
from commit `ab582f7` onwards. If you see this error, pull the latest `main` and re-import the AMP.

## `RuntimeError: Runner.run() cannot be called from a running event loop` when the application starts

Workbench starts applications inside an interactive kernel that already runs an asyncio event loop. From the commit after `51a573e`, `amp/launch_app.py` starts the web server as a child process, which keeps its own loop.
Pull the latest `main`, then restart the application (Applications → Semantic Forge → Restart). The setup job does not need to run again.
