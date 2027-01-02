# Changelog

## Unreleased

### Changed
- Simpler footer: logo, links and GitHub on one line, then data credits, legal links and the AirSense name. The longer notes moved to the About page.

## 2 January 2027, header and footer

### Changed
- Header links now show on tablet widths, and header buttons are larger
- Footer links are grouped, and the footer uses the full width
- Larger touch targets on tablets

### Fixed
- Clicking the logo no longer leaves `#/` in the address

## 2 January 2027

### Added
- About, FAQ, Privacy, Terms, Contact, Status and "page not found" screens
- Header links and a footer with links to every page
- "Delete my data" button and `POST /api/push/forget`
- Link preview picture, `robots.txt`, `security.txt`, security policy, MIT licence
- Monthly dependency update checks

### Changed
- Location is rounded to about 1 km before it is sent
- Turning city alerts off also removes quiet hours when nothing else needs them

### Security
- Server logs no longer record query strings (location, searches, questions)
- API keys are removed from error text shown to the public
- The quiet-hours table has a size limit
