# @0x5e/homebridge-tuya-platform: the maintained fork of Tuya's official
# Homebridge plugin (tuya/tuya-homebridge stopped at 1.5.0 in 2023, and
# gokselb/tuya-homebridge-pet-feeder is an unmodified copy of it). This fork
# adds the pet feeder category (cwwsq) and camera streaming (sp).
#
# Cloud plugin: it talks to Tuya's OpenAPI (HTTPS) and MQTT broker, not to
# the devices on the LAN.
#
# Bump: change version + src hash, set npmDepsHash = lib.fakeHash, build,
# paste the hash from the error.
{ lib, buildNpmPackage, fetchFromGitHub, homebridge }:

buildNpmPackage (finalAttrs: {
  pname = "homebridge-tuya-platform";
  version = "1.7.0-beta.58";

  src = fetchFromGitHub {
    owner = "0x5e";
    repo = "homebridge-tuya-platform";
    tag = "v${finalAttrs.version}";
    hash = "sha256-6wjpF8SKLtf3rJKhd5d2rmAJPrHAqJfxqt3EHIn6D9g=";
  };

  npmDepsHash = "sha256-sVAiZ9WrDSgYAjUzPUV8Ybk5t0v9wLwMli/y0cEqQz0=";

  # dist/ imports HAP enums from 'homebridge' at runtime. Node resolves
  # modules from the plugin's real (store) path, so link the same homebridge
  # the service runs; identical realpath means Node loads one copy.
  postInstall = ''
    ln -s ${homebridge}/lib/node_modules/homebridge \
      $out/lib/node_modules/@0x5e/homebridge-tuya-platform/node_modules/homebridge
  '';

  passthru.homebridgePluginName = "@0x5e/homebridge-tuya-platform";

  meta = {
    description = "Homebridge plugin for Tuya devices (cloud OpenAPI), 0x5e fork";
    homepage = "https://github.com/0x5e/homebridge-tuya-platform";
    license = lib.licenses.mit;
  };
})
