import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { TaskPage } from "@/components/tasks/task-page";
import { getT } from "@/lib/server-language";

type Props = { params: Promise<{ number: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { number } = await params;
  return { title: (await getT())("Task #{number}", { number }) };
}

export default async function Page({ params }: Props) {
  const { number } = await params;
  if (!/^\d{1,9}$/.test(number)) notFound();
  return <TaskPage number={Number(number)} />;
}
