# Zero-slop guide publishing pipeline

Markdown-first authoring, Pandoc→HTML, automated bundle metadata, x402 checkout hooks.

## Pipeline overview
- Authoring: Markdown with front-matter metadata
- Build: Pandoc + Typst for PDF/EPUB generation
- Metadata: Auto-generated from YAML manifests
- Distribution: x402 payment + Gumroad/Stripe checkout

## Tools & stack
- Pandoc 3.x for multi-format output
- Typst for high-quality PDF typesetting
- Custom EPUB3 generator with validated schemas
- x402 middleware for metered payments

## Features
- Zero hardcoded secrets in build artifacts
- Automated checksum verification
- Instant download delivery post-payment
- Version-controlled releases with changelogs

## Integration points
- GitHub Actions for CI/CD
- Gumroad/Stripe webhook handlers
- x402 payment verification on Base Sepolia
- Automated email delivery via SendGrid