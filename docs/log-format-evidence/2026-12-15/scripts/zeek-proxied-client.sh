set -e
apk add -q curl tcpdump >/dev/null
tcpdump -i eth0 -s 0 -U -w /pcap/capture.pcap not arp and not port 53 2>/dev/null &
TD=$!; sleep 2
curl -s -o /dev/null -x http://squid:3128 -w 'proxy https %{http_code}\n' https://example.org/
curl -s -o /dev/null -x http://squid:3128 -w 'proxy http %{http_code}\n' http://example.com/
curl -sk -o /dev/null -w 'bare-ip https %{http_code}\n' https://1.1.1.1/ || true
sleep 2; kill $TD; sleep 1
