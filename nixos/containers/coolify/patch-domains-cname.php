<?php
// Injects `@include('homelab-cname-hint')` into Coolify's application Domains
// modals (Add domain and Edit domain) so users see the CNAME target for the
// app's deploy server. Idempotent; fails loudly if upstream Coolify changes
// the Add domain anchor line.
$file = '/var/www/html/resources/views/livewire/project/application/domains.blade.php';
$src = file_get_contents($file);
if ($src === false) {
    fwrite(STDERR, "failed to read {$file}\n");
    exit(1);
}

$marker = "@include('homelab-cname-hint')";
$changed = false;

$addAnchor = '<x-forms.domain-input id="newDomainParts" errorId="newDomain" />';
if (! str_contains($src, $addAnchor)) {
    fwrite(STDERR, "warning: Add domain anchor not found in domains.blade.php (Coolify UI changed?)\n");
    exit(1);
}
$addReplacement = $addAnchor . "\n                                    " . $marker;
if (! str_contains($src, $addReplacement)) {
    $src = str_replace($addAnchor, $addReplacement, $src);
    $changed = true;
}

$editAnchor = 'inheritedPortExpression="$wire.editingInheritedPort" />';
if (str_contains($src, $editAnchor)) {
    $editReplacement = $editAnchor . "\n                                " . $marker;
    if (! str_contains($src, $editReplacement)) {
        $src = str_replace($editAnchor, $editReplacement, $src);
        $changed = true;
    }
}

if ($changed) {
    if (file_put_contents($file, $src) === false) {
        fwrite(STDERR, "failed to write {$file}\n");
        exit(1);
    }
    chown($file, 'www-data');
    chgrp($file, 'www-data');
    echo "patched domains.blade.php\n";
} else {
    echo "already patched\n";
}
