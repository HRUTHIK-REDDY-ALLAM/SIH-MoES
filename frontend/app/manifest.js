export const dynamic = "force-static";

export default function manifest() {
  return {
    name: "Varsha: monsoon outlook for Telangana",
    short_name: "Varsha",
    description: "Four-week monsoon outlook and crop advice for every village of Telangana.",
    id: "varsha",
    start_url: "./",
    scope: "./",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#162f6a",
    icons: [
      { src: "icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "icon-full-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: "My village", url: "./farmer/" },
      { name: "Risk maps", url: "./maps/" },
    ],
  };
}
