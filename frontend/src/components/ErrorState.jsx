import { AlertIcon } from "./Icons";
import styles from "./States.module.css";

export function ErrorState({
  title = "Unable to connect",
  message,
  actionLabel = "Retry",
  onRetry,
}) {
  return (
    <div className={styles.errorBox} role="alert">
      <span className={styles.errorIcon}>
        <AlertIcon size={16} />
      </span>
      <div className={styles.errorContent}>
        <p className={styles.errorTitle}>{title}</p>
        {message ? <p className={styles.errorMessage}>{message}</p> : null}
      </div>
      {onRetry ? (
        <button type="button" onClick={onRetry} className={styles.retryButton}>
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}
