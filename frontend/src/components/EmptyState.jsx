import { SearchIcon } from "./Icons";
import styles from "./EmptyState.module.css";

export function EmptyState({
  title = "No matching records",
  description = "Adjust your search query or filters to view results.",
  actionLabel,
  onAction,
}) {
  return (
    <div className={styles.wrapper}>
      <span className={styles.icon}>
        <SearchIcon size={18} />
      </span>
      <h3 className={styles.title}>{title}</h3>
      <p className={styles.description}>{description}</p>
      {actionLabel && onAction ? (
        <button type="button" onClick={onAction} className={styles.actionButton}>
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}
