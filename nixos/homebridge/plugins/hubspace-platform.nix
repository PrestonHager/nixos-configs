# homebridge-hubspace-platform: Hubspace (Home Depot / Afero cloud) Homebridge
# plugin for smart outlets, lights, fans, switches, ACs, locks, water timers,
# and leak sensors.
#
# Bump: change version + src hash, set npmDepsHash = lib.fakeHash, build,
# paste the hash from the error.
{ lib, buildNpmPackage, fetchFromGitHub }:

buildNpmPackage (finalAttrs: {
  pname = "homebridge-hubspace-platform";
  version = "2.1.9";

  src = fetchFromGitHub {
    owner = "ctrlcmdshft";
    repo = "homebridge-hubspace-platform";
    tag = "v${finalAttrs.version}";
    hash = "sha256-QWWfqmO37eRPjAXxxrw/mpTOgZDOz++dtz1rORp9AYE=";
  };

  npmDepsHash = "sha256-ksak3+oMtbF+K+uoOHaPD9EiUr1QrXlx2iQyLp4EjrI=";

  # Runtime imports use the Homebridge API passed to the plugin constructor
  # (only `import type` references 'homebridge' in .d.ts files), so no
  # node_modules/homebridge symlink is required.
  passthru.homebridgePluginName = "homebridge-hubspace-platform";

  meta = {
    description = "Homebridge plugin for Hubspace smart home devices (Afero cloud)";
    homepage = "https://github.com/ctrlcmdshft/homebridge-hubspace-platform";
    license = lib.licenses.mit;
  };
})
