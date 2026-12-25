# WeAreBoss

A WHM plugin that controls which domains can open WHM (port 2087) and cPanel (port 2083), sends port 80 to https, and looks after Cloudflare on the server.

Created by [Rahul Verma](https://github.com/veerahulverma).

## What it does

For each main domain, and for each port, choose one:

| Choice | Main domain | Subdomains |
|---|---|---|
| Allow | Opens | Opens |
| Host only | Opens | Blocked |
| Block | Blocked | Blocked |

The server's own hostname always stays open, so you cannot lock yourself out of WHM. Websites are not affected.

### HTTPS Redirect

Port 80 stays open but only redirects to https. You can leave out single domains, together with their subdomains. When you save, each newly added domain is tested through its public address. If Cloudflare still reaches it on port 80 (SSL mode Flexible), it is left off, because a redirect would loop. A second test after saving takes out any domain that loops anyway.

### Cloudflare

- **Address list:** once a day the official Cloudflare list is read. The firewalld sets `cloudflare4` and `cloudflare6` and the `RemoteIPTrustedProxy` lines in Apache are updated. The sets and the rules that use them have to exist already.
- **Tunnels:** every 10 minutes, each `cloudflared` system service and each `cloudflared` in a saved PM2 list is checked. One that is down is started. If it does not come back, the WHM contact address gets an email, at most once an hour.

All three are off after a new install.

## Requirements

- cPanel/WHM with firewalld running
- Root access

## Install

```
git clone https://github.com/veerahulverma/weareboss.git
cd weareboss
bash install.sh
```

Then open **WHM > Plugins > WeAreBoss**.

## Updates

Open the **About** page. When this repository has newer plugin files, an **Update** button appears with the list of changes. Nothing is installed until you press it. You can go back to the earlier version from the same page. Your choices are kept, and the new version applies them again.

To release a change, edit the files in `plugin/`, **raise the number** in `plugin/VERSION`, and push to `main`. Without a higher number, no update is offered. Only the newest commit on `main` can be installed.

**Keep this GitHub account protected with two-step login.** Updates run as root on every server that installs them.

## How it works

The plugin reads the domain name at the start of each encrypted connection and rejects blocked names through firewalld. The kernel holds each new connection until that name is checked, so a blocked request never starts a cPanel process. Once anything is blocked, connections that name no domain of this server are refused too. Behind Cloudflare, some domains connect without a name. Those are closed even when set to Allow or Host only, so use the server's own hostname for them, or set their SSL mode to Full in Cloudflare and test again.

## Remove

```
bash uninstall.sh
```
