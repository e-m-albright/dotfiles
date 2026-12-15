# Private site access

Tailscale Serve proxies one loopback service at `127.0.0.1:8765` to HTTPS
port 8443 on the tailnet. Keep the origin on loopback and never enable Funnel.
Use the personal profile only. Review which devices have access before enabling it.

1. Start the site on the Mac and check it locally. Dotfiles does not run the origin.
2. Use `dfs remote on --dry-run` to preview, then `dfs remote on` to connect
   Tailscale and configure Serve. With an existing connection, use
   `dfs remote on --no-tailscale` to skip the connection step.
3. Check `dfs remote status` for connectivity, the private URL and sleep prevention.
   Open that URL on another authorized device on the same tailnet.
   A configured URL alone does not establish that the origin is responding.
4. Use `dfs remote off` to disconnect this Mac from Tailscale. This affects
   every tailnet service on the Mac. The Serve configuration persists across
   reconnects. Use `dfs remote tailscale --up` to reconnect.

If the site is unreachable, check the origin, Mac wake state, both devices'
Tailscale connections, access policy and `tailscale serve status` in that order.
The Mac must be awake. This command does not provide independent hosting.

Paseo and Herdr were retired in December 2026. Revisit a coding client only
if remote terminal sessions are needed. On an older installation, stop the
managed Paseo login item before uninstalling the app. Package reconciliation
does not remove existing apps or erase session history.
