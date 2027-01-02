@php
    $cnameMapRaw = getenv('COOLIFY_SERVER_CNAME_MAP') ?: '{}';
    $cnameMap = json_decode($cnameMapRaw, true);
    if (! is_array($cnameMap)) {
        $cnameMap = [];
    }
    $hintServer = $application?->destination?->server ?? null;
    $cnameTarget = null;
    if ($hintServer) {
        $cnameTarget = $cnameMap[$hintServer->name]
            ?? $cnameMap[$hintServer->ip]
            ?? $cnameMap['default']
            ?? null;
    }
@endphp

@if ($cnameTarget)
    <div x-data="{ copied: false }"
        class="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-xs text-neutral-800 dark:text-neutral-200">
        <div class="font-semibold">
            DNS setup for <span class="font-mono">{{ $hintServer->name }}</span>
        </div>
        <div class="mt-1 flex flex-wrap items-center gap-2">
            <span>Point a <strong>CNAME</strong> record to</span>
            <code class="rounded bg-black/10 px-1.5 py-0.5 font-mono text-[12px] dark:bg-white/10">{{ $cnameTarget }}</code>
            <button type="button"
                @click="navigator.clipboard.writeText(@js($cnameTarget)); copied = true; setTimeout(() => copied = false, 2000)"
                class="rounded border border-sky-500/40 px-2 py-0.5 text-[11px] font-medium hover:bg-sky-500/20">
                <span x-show="!copied">Copy</span>
                <span x-show="copied" x-cloak>Copied!</span>
            </button>
        </div>
        <div class="mt-1.5 text-[11px] opacity-80">
            Apex domains: use CNAME flattening (e.g. Cloudflare). If proxied through Cloudflare, set SSL/TLS to <strong>Full (strict)</strong>.
            Use <code>http://</code> here &mdash; <code>ace</code>'s Caddy terminates HTTPS automatically.
            Subdomains under <code>*.apps.prestonhager.com</code> are routed automatically with no DNS setup.
        </div>
    </div>
@endif
