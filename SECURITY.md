# Security

## Reporting a vulnerability

Please keep exploit details, sensitive inputs and credentials out of
public issues and pull requests. If GitHub offers **Report a vulnerability**
in the [Security tab](https://github.com/arakhmati/promptc/security),
use that private form. Otherwise, open a public issue asking the maintainer
for a private contact channel and omit details of the vulnerability.

Once a private channel is available, share the affected version or commit,
platform, impact and a minimal reproduction with sensitive data removed.
Revoke any exposed credentials through the issuing service.

## Running projects safely

Treat a PromptC checkout like any other source distribution. Review
generated code, dependencies, adapters, toolchain settings and rebuild
commands before execution. A matching lock tells you which bytes were
recorded. It cannot establish who wrote them or whether they are safe.

Use an isolated environment without secrets for unfamiliar work. Model
requests can include prompts and project source. Check the model endpoint
and the data it will receive before generating code. Review changes to
the implementation and its locks together.
