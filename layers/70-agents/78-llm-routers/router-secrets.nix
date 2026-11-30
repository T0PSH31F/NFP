# Provider and Router Secrets for NFP LLM Stack (OmniRoute, FreeLLMAPI, FreeLLMPool)
# Maps provider API keys from the central secrets file to per-service env files.
{
  config,
  lib,
  ...
}:
let
  secretsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
  aiCfg = config.services.ai-services;
  mkSecret = _: {
    sopsFile = secretsFile;
    owner = "root";
    group = "root";
    mode = "0400";
  };
  p = config.sops.placeholder;
in
{
  config = lib.mkIf (aiCfg.omniroute.enable || aiCfg.freellmapi.enable || aiCfg.freellmpool.enable) {
    sops = {
      secrets = lib.genAttrs [
        "openrouter_api_key_1"
        "openrouter_api_key_2"
        "openrouter_api_key_3"
        "anthropic_api_key"
        "gemini_api_key_lovelain"
        "gemini_api_key_we77"
        "nous_api_key"
        "groq_api_key"
        "cerebras_api_key"
        "github_models_api"
        "nvidia_api_key"
        "extremerouter_api_key"
        "omniroute_api_key"
        "freellmapi_encryption_key"
      ] mkSecret;

      templates = {
        "omniroute-env" = lib.mkIf aiCfg.omniroute.enable {
          content = ''
            ANTHROPIC_API_KEY=${p.anthropic_api_key}
            GEMINI_API_KEY=${p.gemini_api_key_we77}
            OPENROUTER_API_KEY=${p.openrouter_api_key_1}
            GROQ_API_KEY=${p.groq_api_key}
            CEREBRAS_API_KEY=${p.cerebras_api_key}
            GITHUB_MODELS_API=${p.github_models_api}
            NVIDIA_API_KEY=${p.nvidia_api_key}
            NOUS_API_KEY=${p.nous_api_key}
            EXTREMEROUTER_API_KEY=${p.extremerouter_api_key}
            OMNIROUTE_API_KEY=${p.omniroute_api_key}
            API_KEY=${p.extremerouter_api_key}
            JWT_SECRET=${p.extremerouter_api_key}
          '';
          owner = "root";
          group = "root";
          mode = "0400";
        };

        "freellmapi-env" = lib.mkIf aiCfg.freellmapi.enable {
          content = ''
            ENCRYPTION_KEY=${p.freellmapi_encryption_key}
            OPENROUTER_API_KEY=${p.openrouter_api_key_1}
            GROQ_API_KEY=${p.groq_api_key}
            CEREBRAS_API_KEY=${p.cerebras_api_key}
            GEMINI_API_KEY=${p.gemini_api_key_we77}
            GITHUB_MODELS_API_KEY=${p.github_models_api}
            NVIDIA_API_KEY=${p.nvidia_api_key}
          '';
          owner = "freellmapi";
          group = "freellmapi";
          mode = "0400";
        };

        "freellmpool-env" = lib.mkIf aiCfg.freellmpool.enable {
          content = ''
            GROQ_API_KEY=${p.groq_api_key}
            CEREBRAS_API_KEY=${p.cerebras_api_key}
            GITHUB_TOKEN=${p.github_models_api}
            NVIDIA_API_KEY=${p.nvidia_api_key}
            OPENROUTER_API_KEY=${p.openrouter_api_key_1}
          '';
          owner = "freellmpool";
          group = "freellmpool";
          mode = "0400";
        };
      };
    };
  };
}
