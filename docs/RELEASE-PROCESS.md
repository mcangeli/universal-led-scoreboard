# Stable release process (Core, plugins, website)

Apply this checklist to every stable ULS Core release, including patch releases. Development commits and alpha/beta/RC branch updates must not change the website's advertised stable release. Plugin-only releases have their own independent versions; website plugin descriptions/catalog links should be synchronized when the public inventory changes.

## 1. Candidate and acceptance

- [ ] Confirm intended release version, candidate branch/commit, and scope; update package version, changelog, documentation and regression tests.
- [ ] Run the complete Core suite: `python3 -m unittest discover -s tests -p 'test_*.py'`. Record actual run/pass/fail/skip counts, relevant plugin suites, and limitations. Keep release-candidate changes off main until operator/designated hardware validation appropriate to the change.
- [ ] Check upgrade and configuration preservation, priority/rotation and failure recovery as relevant. Only claim live-provider or physical hardware configurations actually validated.
- [ ] After acceptance, confirm candidate ancestry and no unexpected changes; merge/fast-forward main, create the matching tag and publish the stable GitHub release. Verify main/tag/release identity and release notes.

## 2. Synchronize the ULS website (required for every stable Core release)

Repository: [mcangeli/uls-website](https://github.com/mcangeli/uls-website). Public site: [uls.dadstoolbx.com](https://uls.dadstoolbx.com/).

- [ ] Check the published latest stable GitHub release; use that version, not a development branch or a prerelease.
- [ ] Update install heading and current release-notes links in `dist/index.html`. Installation commands must use stable main. Retain accurate historical feature-introduction links when appropriate.
- [ ] Review supported sports count and descriptions, plugin inventory/links, hardware and provider caveats, demo capabilities, installation guide, and any stale development-only/version wording. Do not advertise untested panel sizes, unimplemented features, or real-time simulation data.
- [ ] Keep automated content tests synchronized with the new stable version and any intentional sports/plugin changes. Run `python3 -m unittest discover -s tests`, `node --check dist/assets/site.js`, and `node --test tests/site.test.cjs` in the website repo.
- [ ] Commit the tested site update to website main and record Core release/tag SHA and website commit SHA in the release handoff.
- [ ] Deploy website main via the owner's existing deployment workflow (private website operations guide). If direct server access is unavailable, tell the owner explicitly that deployment is pending and provide the established commands:
  ```bash
  cd ~/uls-website
  ./ops/deploy-website.sh
  ./ops/deploy-website.sh --apply
  ```
- [ ] Verify the public HTTPS homepage and demo, stable install version and release notes link after deployment. If blocked by access or cache, report that separately; do not claim the public website was updated merely because the repository was committed.

## 3. Release handoff

Record release version, Core and site commits, automated results, operator validation, stable update instructions, and any remaining limitations. The Core release may be published before the website sync, but do not mark the full release workflow complete until website deployment is verified or explicitly handed off as pending.
