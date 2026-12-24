{
  config,
  lib,
  pkgs,
  ...
}:
with lib;
{
  options.hardware.audio.pipewire.enable = mkEnableOption "PipeWire audio system";

  config = mkIf config.hardware.audio.pipewire.enable {
    # PipeWire configuration
    security.rtkit.enable = true;

    services.pipewire = {
      enable = true;
      alsa.enable = true;
      alsa.support32Bit = true;
      pulse.enable = true;
      wireplumber.enable = true;

      # Built-in WebRTC Acoustic Echo Cancellation + Noise Suppression virtual mic.
      # Uses monitor.mode = true so active speaker media is subtracted from the mic
      # without altering default playback routing; node.passive = true uses 0% CPU when idle.
      extraConfig.pipewire."99-starvox-aec" = {
        "context.modules" = [
          {
            name = "libpipewire-module-echo-cancel";
            args = {
              "library.name" = "aec/libspa-aec-webrtc";
              "node.latency" = "1024/48000";
              "monitor.mode" = true;
              "aec.args" = {
                "webrtc.gain_control" = true;
                "webrtc.noise_suppression" = true;
                "webrtc.high_pass_filter" = true;
              };
              "capture.props" = {
                "node.name" = "starvox_aec_capture";
                "node.description" = "Starvox AEC Mic Capture";
                "node.passive" = true;
              };
              "source.props" = {
                "node.name" = "starvox_aec_source";
                "node.description" = "Starvox Noise-Suppressed Mic (WebRTC AEC)";
                "media.class" = "Audio/Source";
              };
            };
          }
        ];
      };
    };

    # Audio packages
    environment.systemPackages = with pkgs; [
      # Audio control
      pavucontrol
      pulsemixer
      alsa-utils

      # Audio tools
      audacity
      pipewire.jack # pw-jack wrapper (replaces deprecated global services.pipewire.jack.enable)
      pulseaudio

      # Bluetooth audio
      bluez
      bluez-tools
    ];

    # Disable PulseAudio (conflicts with PipeWire)
    services.pulseaudio.enable = false;

    # Audio group for user
    users.groups.audio = { };
  };
}
