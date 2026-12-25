import { useT } from "@/components/language";
import { FormError } from "@/components/page";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogFooter } from "@/components/ui/dialog";

/** The two answers to a question before something that cannot be undone. They end a dialog. */
export function Answers({
  yes,
  onYes,
  isBusy,
  onKeep,
  error,
}: {
  /** What happens: "Delete". */
  yes: string;
  onYes: () => void;
  isBusy: boolean;
  /** Back to what the dialog showed before. Without it, the dialog closes. */
  onKeep?: () => void;
  error?: unknown;
}) {
  const t = useT();
  const keep = (
    <Button autoFocus variant="ghost" onClick={onKeep}>
      {t("Keep it")}
    </Button>
  );
  return (
    <>
      {error != null && (
        <DialogBody>
          <FormError error={error} />
        </DialogBody>
      )}
      <DialogFooter className="border-t-0">
        {onKeep ? keep : <DialogClose asChild>{keep}</DialogClose>}
        <Button variant="destructive" aria-disabled={isBusy} onClick={() => !isBusy && onYes()}>
          {yes}
        </Button>
      </DialogFooter>
    </>
  );
}
