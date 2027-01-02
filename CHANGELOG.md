# Changelog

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
