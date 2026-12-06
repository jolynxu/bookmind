import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Bundles only the files needed to run, which keeps the Docker image small.
  output: "standalone",
};

export default nextConfig;
