/** Enforce explicit enrollment at Firebase's public recovery endpoint. */
import { initializeApp } from "firebase-admin/app";
import { getAuth } from "firebase-admin/auth";
import { defineString } from "firebase-functions/params";
import { beforeEmailSent } from "firebase-functions/v2/identity";
import { checkPasswordRecovery } from "./recovery.js";

initializeApp();

const accountReader = defineString("AUTH_GUARD_SERVICE_ACCOUNT");

export const guardPasswordReset = beforeEmailSent({ serviceAccount: accountReader }, (event) =>
  checkPasswordRecovery(event, (email) => getAuth().getUserByEmail(email)),
);
