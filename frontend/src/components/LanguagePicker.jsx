import { LANGUAGES } from "../i18n";

export default function LanguagePicker({ lang, onChange }) {
  return (
    <label className="inline-field">Advice in
      <select value={lang} onChange={(e) => onChange(e.target.value)}>
        {LANGUAGES.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </select>
    </label>
  );
}
