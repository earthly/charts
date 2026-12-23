{{/* A family marker followed by the network bits, including partial octets. */}}
{{- define "lunar.gitCacheNetworkPrefix" -}}
{{- $invalid := printf "gitCache.networkPolicy: %q must be an IPv4 or IPv6 network CIDR" . -}}
{{- $cidr := splitList "/" . -}}
{{- if or (ne (len $cidr) 2) (not (regexMatch "^(0|[1-9][0-9]{0,2})$" (last $cidr))) -}}
{{- fail $invalid -}}
{{- end -}}
{{- $ip := first $cidr -}}
{{- $prefix := atoi (last $cidr) -}}
{{- $width := ternary 128 32 (contains ":" $ip) -}}
{{- $sides := splitList "::" $ip -}}
{{- if or (gt (len $sides) 2) (gt $prefix $width) -}}{{ fail $invalid }}{{- end -}}

{{- $parts := list -}}
{{- range $i, $side := $sides -}}
{{- $bits := "" -}}
{{- if $side -}}
{{- $words := splitList ":" $side -}}
{{- range $j, $word := $words -}}
{{- if regexMatch "^[0-9A-Fa-f]{1,4}$" $word -}}
{{- $bits = printf "%s%016b" $bits (int (printf "0x%s" $word)) -}}
{{- else -}}
{{- /* A dotted quad can stand alone or end an IPv6 address. */ -}}
{{- $octets := splitList "." $word -}}
{{- if or (ne (len $octets) 4) (ne (add1 $i) (len $sides)) (ne (add1 $j) (len $words)) -}}
{{- fail $invalid -}}
{{- end -}}
{{- range $octet := $octets -}}
{{- if or (not (regexMatch "^(0|[1-9][0-9]{0,2})$" $octet)) (gt (atoi $octet) 255) -}}
{{- fail $invalid -}}
{{- end -}}
{{- $bits = printf "%s%08b" $bits (atoi $octet) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- $parts = append $parts $bits -}}
{{- end -}}

{{- /* A single :: must replace at least one 16-bit group. */ -}}
{{- $missing := sub $width (len (join "" $parts)) | int -}}
{{- if or (and (eq (len $parts) 1) (ne $missing 0)) (and (eq (len $parts) 2) (lt $missing 16)) -}}
{{- fail $invalid -}}
{{- end -}}
{{- $address := join (repeat $missing "0") $parts -}}
{{- /* Kubernetes rejects IPv4-mapped IPv6 addresses (::ffff:0:0/96). */ -}}
{{- if hasPrefix (printf "%s%s" (repeat 80 "0") (repeat 16 "1")) $address -}}
{{- fail $invalid -}}
{{- end -}}
{{- if contains "1" (substr $prefix $width $address) -}}
{{- fail (printf "%s without host bits set" $invalid) -}}
{{- end -}}
{{- printf "%d:%s" $width (substr 0 $prefix $address) -}}
{{- end -}}

{{- define "lunar.validateGitCacheIPBlock" -}}
{{- $network := include "lunar.gitCacheNetworkPrefix" .cidr -}}
{{- range $exception := .except -}}
{{- $subnet := include "lunar.gitCacheNetworkPrefix" $exception -}}
{{- if or (eq $network $subnet) (not (hasPrefix $network $subnet)) -}}
{{- fail (printf "gitCache.networkPolicy: ipBlock.except entry %q must be a strict subnet of %q" $exception $.cidr) -}}
{{- end -}}
{{- end -}}
{{- end -}}
