import { RefreshIcon } from "./Icons";
import styles from "./States.module.css";

export function LoadingState({ message = "Loading data..." }) {
  return (
    <div className={styles.loadingBox} role="status" aria-live="polite">
      <RefreshIcon size={15} className={styles.spin} />
      <span>{message}</span>
    </div>
  );
}
