import { Config } from "@remotion/cli/config";

// JPEG frames are much faster than PNG and the picture has no transparency to keep.
Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
