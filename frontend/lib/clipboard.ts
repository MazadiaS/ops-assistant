import { notify } from "@/lib/notify";
import { spoken } from "@/lib/speak";

export async function copyText(text: string, message: string) {
  try {
    await navigator.clipboard.writeText(text);
    notify.success(message);
  } catch {
    // Not available on plain http:// addresses, or not allowed.
    notify.error(spoken()("Your browser did not allow copying. Please copy it by hand."), {
      description: text,
    });
  }
}
