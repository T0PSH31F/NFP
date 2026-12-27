# Provider and Router Secrets for NFP LLM Stack (LiteLLM OSS / Legacy Routers)
# Maps verified SOPS provider API keys from central external_services.yaml to tmpfs /run/secrets.
{
  config,
  lib,
  ...
}:
let
  secretsFile = ../../00-cyberia/03-treasure/secrets/external_services.yaml;
  aiCfg = config.services.ai-services;
  erEnabled = config.layers.layer-78.llm-routers.extreme-router.enable or false;
  litellmEnabled = config.layers.layer-78.llm-routers.litellm.enable or false;
  mkSecret = _: {
    sopsFile = secretsFile;
    owner = "root";
    group = "root";
    mode = "0400";
  };
  p = config.sops.placeholder;
in
{
  config = lib.mkIf (aiCfg.omniroute.enable || erEnabled || litellmEnabled) {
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
        "groq_api_key_ll"
        "cerebras_api_key"
        "mistral_api_key"
        "mistral_api_key_2"
        "chutes_api_key_we77"
        "chutes_api_key_ll"
        "github_models_api"
        "nvidia_api_key"
        "nvidia_api_key_ll"
        "cloudflare_workers_ai_account_id"
        "cloudflare_workers_ai_token"
        "cohere_api_key"
        "cohere_api_key_2"
        "qwencloud_api_key"
        "xiaomi_mimo_api_key_wright"
        "xiaomi_mimo_api_key_jasmine"
        "extremerouter_api_key"
        "omniroute_api_key"
        "langfuse_public_key"
        "langfuse_secret_key"
      ] mkSecret;

      templates = {
        "omniroute-env" = {
          content = ''
            ANTHROPIC_API_KEY=${p.anthropic_api_key}
            GEMINI_API_KEY=${p.gemini_api_key_we77}
            GEMINI_API_KEY_LL=${p.gemini_api_key_lovelain}
            OPENROUTER_API_KEY=${p.openrouter_api_key_1}
            OPENROUTER_API_KEY_2=${p.openrouter_api_key_2}
            OPENROUTER_API_KEY_3=${p.openrouter_api_key_3}
            GROQ_API_KEY=${p.groq_api_key}
            GROQ_API_KEY_LL=${p.groq_api_key_ll}
            CEREBRAS_API_KEY=${p.cerebras_api_key}
            MISTRAL_API_KEY=${p.mistral_api_key}
            MISTRAL_API_KEY_2=${p.mistral_api_key_2}
            CHUTES_API_KEY_WE77=${p.chutes_api_key_we77}
            CHUTES_API_KEY_LL=${p.chutes_api_key_ll}
            GITHUB_MODELS_API=${p.github_models_api}
            NVIDIA_API_KEY=${p.nvidia_api_key}
            NVIDIA_API_KEY_LL=${p.nvidia_api_key_ll}
            CLOUDFLARE_WORKERS_AI_ACCOUNT_ID=${p.cloudflare_workers_ai_account_id}
            CLOUDFLARE_WORKERS_AI_TOKEN=${p.cloudflare_workers_ai_token}
            COHERE_API_KEY=${p.cohere_api_key}
            COHERE_API_KEY_2=${p.cohere_api_key_2}
            QWENCLOUD_API_KEY=${p.qwencloud_api_key}
            XIAOMI_MIMO_API_KEY_WRIGHT=${p.xiaomi_mimo_api_key_wright}
            XIAOMI_MIMO_API_KEY_JASMINE=${p.xiaomi_mimo_api_key_jasmine}
            NOUS_API_KEY=${p.nous_api_key}
            EXTREMEROUTER_API_KEY=${p.extremerouter_api_key}
            OMNIROUTE_API_KEY=${p.omniroute_api_key}
            API_KEY=${p.extremerouter_api_key}
            LANGFUSE_PUBLIC_KEY=${p.langfuse_public_key}
            LANGFUSE_SECRET_KEY=${p.langfuse_secret_key}
            LANGFUSE_HOST=http://luffy.nfp.nix:3005
            LANGFUSE_BASE_URL=http://luffy.nfp.nix:3005
            OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
            OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
          '';
          owner = "root";
          group = "root";
          mode = "0400";
        };
      }
      // lib.optionalAttrs litellmEnabled {
        "litellm-env" = {
          content = ''
            ANTHROPIC_API_KEY=${p.anthropic_api_key}
            GEMINI_API_KEY=${p.gemini_api_key_we77}
            GEMINI_API_KEY_LL=${p.gemini_api_key_lovelain}
            OPENROUTER_API_KEY=${p.openrouter_api_key_1}
            OPENROUTER_API_KEY_2=${p.openrouter_api_key_2}
            OPENROUTER_API_KEY_3=${p.openrouter_api_key_3}
            GROQ_API_KEY=${p.groq_api_key}
            GROQ_API_KEY_LL=${p.groq_api_key_ll}
            CEREBRAS_API_KEY=${p.cerebras_api_key}
            MISTRAL_API_KEY=${p.mistral_api_key}
            MISTRAL_API_KEY_2=${p.mistral_api_key_2}
            CHUTES_API_KEY_WE77=${p.chutes_api_key_we77}
            CHUTES_API_KEY_LL=${p.chutes_api_key_ll}
            GITHUB_MODELS_API=${p.github_models_api}
            NVIDIA_API_KEY=${p.nvidia_api_key}
            NVIDIA_API_KEY_LL=${p.nvidia_api_key_ll}
            CLOUDFLARE_ACCOUNT_ID=${p.cloudflare_workers_ai_account_id}
            CLOUDFLARE_API_KEY=${p.cloudflare_workers_ai_token}
            COHERE_API_KEY=${p.cohere_api_key}
            COHERE_API_KEY_2=${p.cohere_api_key_2}
            QWENCLOUD_API_KEY=${p.qwencloud_api_key}
            XIAOMI_MIMO_API_KEY_WRIGHT=${p.xiaomi_mimo_api_key_wright}
            XIAOMI_MIMO_API_KEY_JASMINE=${p.xiaomi_mimo_api_key_jasmine}
            NOUS_API_KEY=${p.nous_api_key}
            LANGFUSE_PUBLIC_KEY=${p.langfuse_public_key}
            LANGFUSE_SECRET_KEY=${p.langfuse_secret_key}
            LANGFUSE_HOST=http://127.0.0.1:3005
            OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
            OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
            OTEL_SERVICE_NAME=litellm-gateway
          '';
          owner = "litellm";
          group = "litellm";
          mode = "0400";
        };
      };
    };
  };
}
