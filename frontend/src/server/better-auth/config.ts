import { betterAuth } from "better-auth";
import { jwt } from "better-auth/plugins";
import { Pool } from "pg";

export const auth = betterAuth({
  database: new Pool({
    connectionString:
      process.env.DATABASE_URL ??
      "postgresql://deerflow:deerflow@localhost:5432/deerflow",
  }),
  emailAndPassword: {
    enabled: true,
  },
  plugins: [jwt()],
});

export type Session = typeof auth.$Infer.Session;
