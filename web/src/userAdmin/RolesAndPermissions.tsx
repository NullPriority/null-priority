import { useRef, useState } from "react";
import { Confirmation, Feedback, useAdminAction, useDirectory } from "./AdminUI";
import { type Access, type Role, admin, blankRole, getDirectory, send } from "./types.ts";

export function RolesPanel({ access, refreshAccess, onRoleChange }: {
  access: Access; refreshAccess: () => void; onRoleChange: () => void;
}) {
  const { directory, setDirectory, directoryError } = useDirectory();
  const [role, setRole] = useState<Role>(blankRole);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const deleteTrigger = useRef<HTMLButtonElement>(null);
  const editorHeading = useRef<HTMLHeadingElement>(null);
  const { busy, notice, setNotice, run } = useAdminAction();
  const can = (permission: string) => access.permissions.includes(permission);
  const stored = directory?.roles.find(item => item.role_id === role.role_id);
  const editable = (stored?.permissions ?? []).every(can);

  function selectRole(next: Role) {
    setRole(next);
    setConfirmDelete(false);
    setNotice(undefined);
    requestAnimationFrame(() => editorHeading.current?.focus());
  }

  return <div className="admin-workspace">
    <section className="admin-panel" aria-labelledby="role-directory-title">
      <div className="admin-panel-heading">
        <h2 id="role-directory-title">Role directory</h2>
        <button type="button" className="secondary-button" disabled={busy || !directory}
          onClick={() => selectRole(blankRole)}>New role</button>
      </div>
      {directoryError ? <p className="admin-list-state" role="alert">{directoryError}</p>
        : !directory ? <p className="admin-list-state" role="status">Loading roles…</p>
        : directory.roles.length === 0 ? <p className="admin-list-state">No roles created.</p>
        : <ul className="admin-list">
          {directory.roles.map(item => <li key={item.role_id}>
            <button type="button" className="admin-row" disabled={busy} aria-pressed={item.role_id === role.role_id}
              onClick={() => selectRole(item)}>
              <span className="admin-row-text"><strong>{item.name}{item.implicit ? " · All players" : ""}</strong>
                <span className="admin-muted">{item.permissions.length} {item.permissions.length === 1 ? "permission" : "permissions"}</span></span>
            </button>
          </li>)}
        </ul>}
    </section>
    {directory && <section className="admin-panel admin-detail" aria-labelledby="role-editor-title">
      <header className="admin-selection-heading">
        <h2 id="role-editor-title" tabIndex={-1} ref={editorHeading}>{stored ? "Edit role" : "Create a role"}</h2>
      </header>
      <form className="admin-detail-section admin-role-form" onSubmit={event => {
        event.preventDefault();
        if (!editable) return;
        void run(async () => {
          const name = role.name.trim();
          const saved = await send<{ role_id: string }>(admin + "/roles/" + encodeURIComponent(role.role_id), "PUT", {
            name, permissions: role.permissions,
          });
          setRole({ ...role, name, role_id: saved.role_id });
          refreshAccess();
          onRoleChange();
          setDirectory(await getDirectory());
          setNotice({ kind: "success", text: "Role saved." });
        });
      }}>
        {!editable && <p className="admin-muted">This role includes permissions you can’t manage.</p>}
        {role.implicit && <p className="admin-muted">Changes apply to all players, including current guests.
          Other roles can grant these actions separately. Every eligible human can approve or decline a rewind.</p>}
        <label>Role name<input required maxLength={60} value={role.name} disabled={role.implicit || !editable || busy}
          onChange={event => setRole({ ...role, name: event.target.value })} /></label>
        <fieldset>
          <legend>Permissions</legend>
          {directory.permissions.filter(permission => !role.implicit || permission.player).map(permission => <label key={permission.key} className="admin-permission-check">
            <input type="checkbox" disabled={busy || !editable || !can(permission.key)}
              checked={role.permissions.includes(permission.key)} onChange={event => setRole({
                ...role, permissions: event.target.checked
                  ? [...role.permissions, permission.key] : role.permissions.filter(key => key !== permission.key),
              })} />
            <span>{permission.label}</span>
            {permission.match_scope && !role.implicit && <small>Match scope available</small>}
          </label>)}
        </fieldset>
        <button type="submit" disabled={busy || confirmDelete || !editable || !role.name.trim() || !role.permissions.every(can)}>Save role</button>
        <Feedback notice={notice} />
      </form>
      {stored && !stored.implicit && editable && <div className="admin-detail-section admin-role-delete">
        {confirmDelete ? <Confirmation label="Confirm role deletion" danger busy={busy}
          onCancel={() => {
            setConfirmDelete(false);
            requestAnimationFrame(() => deleteTrigger.current?.focus());
          }} onConfirm={() => {
            setConfirmDelete(false);
            void run(async () => {
              await send(admin + "/roles/" + encodeURIComponent(stored.role_id), "DELETE");
              setRole(blankRole);
              refreshAccess();
              onRoleChange();
              setDirectory(await getDirectory());
              setNotice({ kind: "success", text: "Role deleted." });
            });
          }}>
          <p><strong>Delete {stored.name}?</strong></p>
          <p>This removes the role and revokes every grant that uses it.</p>
        </Confirmation> : <button type="button" ref={deleteTrigger} className="admin-danger" disabled={busy}
          onClick={() => { setNotice(undefined); setConfirmDelete(true); }}>Delete role</button>}
      </div>}
    </section>}
  </div>;
}

export function PermissionsPanel() {
  const { directory, directoryError } = useDirectory();
  return <section className="admin-panel" aria-labelledby="permission-catalog-title">
    <div className="admin-panel-heading"><h2 id="permission-catalog-title">Permission catalog</h2></div>
    {directoryError ? <p className="admin-list-state" role="alert">{directoryError}</p>
      : !directory ? <p className="admin-list-state" role="status">Loading permissions…</p>
      : <table className="admin-permissions">
        <thead><tr><th scope="col">Permission</th><th scope="col">Grant scope</th></tr></thead>
        <tbody>{directory.permissions.map(permission => <tr key={permission.key}>
          <th scope="row"><strong>{permission.label}</strong><code>{permission.key}</code></th>
          <td>{permission.match_scope ? "System-wide or one match" : "System-wide"}</td>
        </tr>)}</tbody>
      </table>}
  </section>;
}
