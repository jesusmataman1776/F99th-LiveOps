# Pennsylvania telemetry recovery — 2026-11-29

DCS build on both hosts: 2.9.32.30490. Operator reported Live Ops restored, then confirmed closing the Pennsylvania relay console stops telemetry. Relaunching the same command reconnects it. Persistent startup remains unverified.

## Fault history
- Pennsylvania status and roster were fresh but both position files were stale.
- Direct execution in the mission Lua state failed: coalition and Group were nil.
- Calling a_do_script in that state also failed: a_do_script was nil. Georgia's working configuration was left unchanged.
- Calling net.dostring_in('scripting', code) restored all four JSON files. Georgia later received valid player coordinates.
- TCP 8766 was not listening. Starting the foreground Python relay restored TCP, HTTP and pilot coordinate transfer.
- The observed relay omitted aircraft_live and related fields. The repository relay supports those fields; the exact deployed revision was not verified.
- Closing the foreground console stops the relay.

## Corrective action
Return JSON from the scripting Lua state, validate the payload in the trusted server hook and write the fixed local files there. Do not relax mission sandbox restrictions. Repository hooks reconstruct the observed repair from existing source; they are not byte-for-byte copies of deployed hooks. Test before replacing a working installation.

## Relay recovery
On Pennsylvania, substitute the private site addresses and active profile:
~~~powershell
Set-Location C:\F99th\LiveOps
py -3 pennsy_feed.py --bind <PA-tailnet-IP> --allow-client <GA-tailnet-IP> --port 8766 --saved-games "<active DCS profile>"
~~~
Keep TCP 8766 restricted to Georgia by firewall and tailnet policy. Never forward it publicly. If aircraft_live is absent, back up and deploy matching relay/pennsy_feed.py and relay/server_details.py together, retaining local configuration.

For persistent operation, stop the foreground relay and run [Install-PennsyRelayTask.ps1](../../relay/Install-PennsyRelayTask.ps1) in elevated PowerShell on Pennsylvania. Supply the private addresses and profile. Use the local Windows account password prompt, never a chat message. The task uses limited privileges, starts at boot and restarts on failure. This installer is proposed and not yet tested on the host.

## Acceptance tests
- On Pennsylvania verify all four telemetry files update repeatedly, approximately every five seconds, during an active mission. Check DCS logs for new snapshot errors.
- Confirm TCP 8766 listens; from Georgia test the port and GET http://<PA-tailnet-IP>:8766/api/pilots.
- Verify live, status_live and aircraft_live, matching mission names, fresh timestamps and valid coordinates when aircraft are present.
- Verify the combined map, Blue and AI filters; retain Red authorization.
- Close the foreground console and retest after 30 seconds. At an approved maintenance window reboot Pennsylvania and repeat. Verify task recovery after a controlled process failure.

## Rollback
Remove the proposed task if needed and restart the original foreground relay. Restore backed-up hooks and relay files if required; restart only the affected DCS host during a maintenance window. Do not publish private addresses, credentials or raw telemetry.
