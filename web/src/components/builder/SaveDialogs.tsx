/**
 * Save / Save As dialogs for force designs (driven by store.saveDialog, see designsSlice).
 *  - conflict: the id already exists on the server -> Overwrite (comments in the file are kept),
 *    Save as a copy instead, or Cancel.
 *  - saveAs: asks for a new id (+ display name); reserved "_" ids and bad characters are explained.
 */
import { Button, Callout, Classes, Dialog, FormGroup, InputGroup } from "@blueprintjs/core";
import { useEffect, useState } from "react";
import { designIdProblem } from "../../store/designsSlice";
import { useStore } from "../../store";
import { HELP } from "../../content/help";

export function SaveDialogs() {
  const dlg = useStore((s) => s.saveDialog);
  const answer = useStore((s) => s.answerSaveDialog);
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  useEffect(() => {
    if (dlg?.kind === "saveAs") {
      setId(dlg.suggestedId);
      setName(dlg.suggestedName);
    }
    // re-seed only when a new Save As dialog opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dlg?.kind, dlg?.kind === "saveAs" ? dlg.suggestedId : ""]);

  const cancel = () => void answer({ action: "cancel" });

  if (dlg?.kind === "conflict") {
    return (
      <Dialog isOpen onClose={cancel} title="Overwrite the saved design?" icon="warning-sign" className="bp5-dark ffs-save-dialog">
        <div className={Classes.DIALOG_BODY} data-testid="save-conflict">
          <p>
            A design with the ID <b className="num">{dlg.id}</b> is already saved on the server.
          </p>
          <p className="ffs-muted">
            <b>Overwrite</b> replaces it with what is in the builder now (comments in the file are kept). Teammates who run or compare
            “{dlg.id}” will get your version. <b>Save as a copy</b> keeps the original and stores yours under a new ID.
          </p>
          {dlg.error && <Callout intent="danger">{dlg.error}</Callout>}
        </div>
        <div className={Classes.DIALOG_FOOTER}>
          <div className={Classes.DIALOG_FOOTER_ACTIONS}>
            <Button text="Cancel" onClick={cancel} data-testid="save-cancel" />
            <Button icon="duplicate" text="Save as a copy…" onClick={() => void answer({ action: "toSaveAs" })} data-testid="save-to-saveas" />
            <Button intent="danger" icon="floppy-disk" text={`Overwrite ${dlg.id}`} loading={dlg.busy} onClick={() => void answer({ action: "overwrite" })} data-testid="save-overwrite" />
          </div>
        </div>
      </Dialog>
    );
  }

  if (dlg?.kind === "saveAs") {
    const problem = id ? designIdProblem(id) : null;
    const submit = () => void answer({ action: "submitSaveAs", id: id.trim(), name });
    return (
      <Dialog isOpen onClose={cancel} title="Save as a new design" icon="duplicate" className="bp5-dark ffs-save-dialog">
        <form
          data-testid="save-as-dialog"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <div className={Classes.DIALOG_BODY}>
            <p className="ffs-muted">{HELP.design_save_as.what}</p>
            <FormGroup label="Design ID (file name)" labelFor="saveas-id" helperText={problem ?? "Letters, digits, _ or -. This is how the design is listed and run."} intent={problem ? "danger" : "none"}>
              <InputGroup id="saveas-id" autoFocus value={id} onChange={(e) => setId(e.target.value.replace(/\s+/g, "_"))} intent={problem ? "danger" : "none"} data-testid="save-as-id" />
            </FormGroup>
            <FormGroup label="Display name" labelFor="saveas-name">
              <InputGroup id="saveas-name" value={name} onChange={(e) => setName(e.target.value)} data-testid="save-as-name" />
            </FormGroup>
            {dlg.error && (
              <Callout intent="danger" data-testid="save-as-error">
                {dlg.error}
              </Callout>
            )}
          </div>
          <div className={Classes.DIALOG_FOOTER}>
            <div className={Classes.DIALOG_FOOTER_ACTIONS}>
              <Button text="Cancel" onClick={cancel} data-testid="save-cancel" />
              <Button type="submit" intent="primary" icon="floppy-disk" text="Save copy" loading={dlg.busy} disabled={!id} data-testid="save-as-submit" />
            </div>
          </div>
        </form>
      </Dialog>
    );
  }
  return null;
}
