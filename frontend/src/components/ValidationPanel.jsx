function checkState(passed) {
  if (passed === true) return { label: "Passed", cls: "check-pass" };
  if (passed === false) return { label: "Failed", cls: "check-fail" };
  return { label: "Not checked", cls: "check-skip" };
}

export default function ValidationPanel({ checks }) {
  const list = checks || [];
  const passed = list.filter((c) => c.passed === true);
  const failed = list.filter((c) => c.passed === false);
  const skipped = list.filter((c) => c.passed === null || c.passed === undefined);

  return (
    <div className="panel">
      <div className="panel-header">
        <h4>Validation Checks</h4>
        <span className="muted-count">
          {passed.length} passed · {failed.length} failed · {skipped.length} not checked
        </span>
      </div>

      {list.length === 0 ? (
        <p className="muted empty-note">No validation checks recorded.</p>
      ) : (
        <ul className="validation-list">
          {list.map((chk, idx) => {
            const state = checkState(chk.passed);
            return (
              <li key={`${chk.name}-${idx}`} className="validation-item">
                <span className={`check-badge ${state.cls}`}>{state.label}</span>
                <span className="mono">{chk.name}</span>
                {chk.detail && <span className="muted">{chk.detail}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

