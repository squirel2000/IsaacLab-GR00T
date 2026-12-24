# Source this before any Pegasus call from the Linux dev box (asus-4090):
#     source agents/shared/tools/common/pegasus_env.sh
# Pegasus (service-cpu-bdml.asus.com, 172.23.51.26) is NOT reachable directly from asus-4090 — not over the lab LAN and
# not by switching Wi-Fi networks. It is reached through an SSH dynamic (SOCKS5) tunnel to gallop-lab-server:
#     ~/bin/oa-proxy    ->   ssh -N -D 127.0.0.1:1080 gallop-lab-server
# (~/.config/oa-server-proxy/oa-server-proxy.pac sends that host to SOCKS5 127.0.0.1:1080 for browsers).
# pegasus.py picks the proxy up from ALL_PROXY and the ASUS CA from REQUESTS_CA_BUNDLE.
if ! ss -ltn 2>/dev/null | grep -q "127.0.0.1:1080"; then
    echo "pegasus_env: SOCKS5 tunnel is not listening on 127.0.0.1:1080 — start ~/bin/oa-proxy first" >&2
    return 3 2>/dev/null || exit 3
fi
export ALL_PROXY=socks5h://127.0.0.1:1080
export REQUESTS_CA_BUNDLE="${PEGASUS_CA_BUNDLE:-$HOME/.config/oa-server-proxy/ca-bundle-with-asus.pem}"
