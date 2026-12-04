# Documentation checks

The documentation workflow runs independently of the macOS build on pull
requests and pushes to main. It also runs weekly and on manual dispatch.

- Markdown: lint tracked documentation for heading marker spacing, indentation,
  and the final newline. Other style rules are not enforced against historical
  engineering notes and templates.
- Spelling: Codespell reports existing findings across Markdown, and fails for
  likely misspellings in newly added lines. Review proper names and technical
  terms rather than changing historical or translated text automatically.
- Links: validate local Markdown links, reference links, images, and heading
  fragments, along with links in the static landing page. Weekly and manual
  main-branch runs check external HTTP destinations; confirmed missing pages
  fail, while network errors and blocked requests are reported as unverified.
- Consistency: compare the documented minimum macOS version and Swift language
  mode with the generated project configuration, and compare the README beta
  version with the landing page download targets in all three languages.

Run the local checks from the repository root:

    npx --yes markdownlint-cli2@0.17.2
    python3 -m pip install codespell==2.4.1 markdown-it-py==3.0.0 PyYAML==6.0.2
    git ls-files -z -- '*.md' '*.markdown' | xargs -0 codespell
    python3 scripts/validate-docs.py --self-test
    python3 scripts/validate-docs.py --links
    python3 scripts/validate-docs.py --consistency

The optional external check is available with
`python3 scripts/validate-docs.py --external`. It makes public HTTP requests
from the development or CI environment, not from the application. Inline code
and code blocks are not treated as links; the external check does not validate
remote page fragments. A successful check is not proof of hardware support or
translation quality; see [hardware QA](QA.md) and the
[contribution guide](../CONTRIBUTING.md).
