import { Suspense } from "react";

import { TaskList } from "@/components/tasks/task-list";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Tasks");

export default function TasksPage() {
  return (
    <Suspense>
      <TaskList />
    </Suspense>
  );
}
