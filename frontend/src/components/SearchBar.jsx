import { CloseIcon, SearchIcon } from "./Icons";
import styles from "./SearchBar.module.css";

export function SearchBar({
  id,
  label,
  value,
  onChange,
  placeholder = "Search...",
}) {
  return (
    <div className={styles.wrapper}>
      {label ? (
        <label htmlFor={id} className={styles.label}>
          {label}
        </label>
      ) : null}
      <div className={styles.inputBox}>
        <span className={styles.searchIcon}>
          <SearchIcon size={15} />
        </span>
        <input
          id={id}
          type="search"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
          className={styles.input}
        />
        {value ? (
          <button
            type="button"
            onClick={() => onChange("")}
            className={styles.clearButton}
            aria-label="Clear search"
          >
            <CloseIcon size={13} />
          </button>
        ) : null}
      </div>
    </div>
  );
}
