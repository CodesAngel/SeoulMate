import type { Metadata } from "next";
import { ConnectGame } from "@/components/connect-game";
import { pageMetadata } from "@/lib/site";

export const metadata: Metadata = pageMetadata({
  title: "Connect two K-drama actors",
  description: "A daily puzzle for K-drama fans: link two actors through the dramas and co-stars they share, in as few steps as you can.",
  path: "/connect",
});

export default function ConnectPage() {
  return (
    <div className="shell screen">
      <h1>Connect the actors</h1>
      <p className="screen-note">
        Go from one actor to the other. Pick a drama, then someone who is in it with them, until you get there.
      </p>
      <ConnectGame />
    </div>
  );
}
