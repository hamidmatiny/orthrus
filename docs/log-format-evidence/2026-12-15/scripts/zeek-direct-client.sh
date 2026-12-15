set -e
apk add -q curl tcpdump bind-tools >/dev/null
tcpdump -i eth0 -s 0 -U -w /pcap/capture.pcap not arp 2>/dev/null &
TD=$!; sleep 2
dig @1.1.1.1 +short example.com A >/dev/null
dig @1.1.1.1 +short example.org AAAA >/dev/null
dig @1.1.1.1 +short does-not-exist.invalid A >/dev/null || true
curl -s -o /dev/null -w 'direct http %{http_code}\n' http://example.com/
curl -s -o /dev/null -w 'direct https %{http_code}\n' https://example.org/
sleep 2; kill $TD; sleep 1
