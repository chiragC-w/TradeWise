import { Children, type ReactNode } from "react";
import {
  Group,
  Panel,
  Separator,
  useDefaultLayout,
} from "react-resizable-panels";

// Adapted from shadcn/ui's Resizable component. License in public/licenses.
export function WorkspacePanels({
  id,
  children,
  first = 50,
}: {
  id: string;
  children: [ReactNode, ReactNode];
  first?: number;
}) {
  const [primary, secondary] = Children.toArray(children);
  const { defaultLayout, onLayoutChanged } = useDefaultLayout({
    id,
    onlySaveAfterUserInteractions: true,
  });
  return (
    <Group
      id={id}
      className="workspacePanels"
      data-slot="resizable-panel-group"
      orientation="horizontal"
      defaultLayout={defaultLayout}
      onLayoutChanged={onLayoutChanged}
    >
      <Panel
        id={id + "-primary"}
        data-slot="resizable-panel"
        minSize="30%"
        defaultSize={first + "%"}
      >
        {primary}
      </Panel>
      <Separator
        data-slot="resizable-handle"
        className="panelGrip"
        aria-label={"Resize " + id + " panels"}
        title="Drag to resize, or use the left and right arrow keys"
      >
        <span aria-hidden="true">⋮</span>
      </Separator>
      <Panel
        id={id + "-secondary"}
        data-slot="resizable-panel"
        minSize="25%"
        defaultSize={100 - first + "%"}
      >
        {secondary}
      </Panel>
    </Group>
  );
}
