# Trace product rename and compatibility

The product, native app/display/executable, CLI (`trace_cli.py`), speech helper, icon resource, browser/editor extension directories, maintained UI text and developer docs now use Trace. Source paths are `extensions/trace-browser` and `extensions/trace-source`; packaging produces `Trace.app`. No visual redesign or retained-history rewriting is part of this change.

Existing installation data stays in its original Application Support/LMemM/data authority; new installs use Application Support/Trace/data. This avoids empty/split memory after an update. Existing .lmemm.pid is recognized so a renamed app cannot start a second tracker against the same store. New runtime files use .trace names. Legacy LMEMM_ environment variables and --lmemm-worker remain accepted, with TRACE_ and --trace-worker primary.

Opaque existing permission/source/native-host IDs deliberately remain stable: com.adityakhuntia.lmemm, com.lmemm.listen, com.lmemm.intentional, com.lmemm.browser, lmemm:explicit-browser-saves and lmemm-note:. Changing them as text would invalidate permissions, scopes or retained citations. They are compatibility identities, not visible product naming. Ad-hoc code-hash changes can still require re-adding the updated app in macOS Accessibility; Refresh observes access, it cannot grant it.

The actual GitHub repository remains Meet-Trace/LMemM; repository URLs and checkout paths are not renamed by a product text replacement. Existing user Project/file names, personal retained text, screenshots, old bundles and acceptance evidence are historical data and remain unchanged. Preexisting private/untracked handoffs are preserved.

The source extension directory is renamed while its installed publisher/name, commands and connection URI remain stable. Update it explicitly from Trace to obtain the renamed display labels; existing external client registrations pointing to an old app path are not silently rewritten. No broad MCP connection is reused, no remote repository renamed, and no release published.

Activity ID salts, synthetic project locators, existing local judge-model tags, MCP registration keys and native saved-window keys also remain stable compatibility identities. They are not renamed into new identities merely for branding.

Historical grouping benchmark fixtures and their oracle labels are preserved verbatim, so a branding edit does not change evaluation truth or baseline metrics. Their legacy project names are test data, not current product surfaces.
