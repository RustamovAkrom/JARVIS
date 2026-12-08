# UI localization coverage

The interface catalogs live in `locales/ui/{en,ru,uz}.json`. `memory.translations`
loads those catalogs from the source tree and from the PyInstaller resource root,
and retains the existing `translate` and `translate_from` APIs for callers.

Run `python -m tools.i18n_coverage --strict` from the repository root to check
literal strings passed to `_tr`, `_t`, `tr`, `translate`, and `in_language` in
`gui/`, plus literal copy in settings rows, sections, and toggle rows that opt
into a translator. Strict mode fails for untranslated phrases, missing/extra
catalog entries, placeholder mismatches, and locale load errors. Its current
scope is 549 helper/settings call sites and 463 distinct phrases; the checked
catalogs cover all 463 phrases with no catalog or placeholder issues.

The app now retranslates catalog-backed text across live Qt labels, buttons,
menus, tabs, list items, tooltips, placeholders, and accessibility text during
manual and external language changes. General, Voice & Audio, Assistant Identity,
and Conversation Memory settings also retranslate their source-backed sections,
rows, choice labels, feedback, and dynamic status. User-entered text and control
data values are preserved. UI strings missing catalog entries and content not
covered by these widget types still need migration; whole-app localization is
not complete.

This is a measurable first pass, not proof that every visible UI string is
localized. The AST scanner cannot recognize dynamic strings, direct widget text
outside opted-in settings rows, or strings assembled at runtime. Those need
incremental migration and review.

## Latest verification

`python -m tools.i18n_coverage --strict` reports **549 call sites**, **463
phrases**, no untranslated phrases, and no catalog missing/extra keys, load
errors, or placeholder mismatches. The catalog loader rejects duplicate JSON
keys. General
Settings, Voice & Audio, Assistant Identity, and Conversation Memory
language-switch and generic widget-tree regressions pass. The full suite after
the latest modernization changes completed with **766 passed, 8 skipped, 67
subtests passed** in 26.46 seconds. The focused i18n test module passed **10
tests** after the scanner began covering onboarding's `_t` helper.
