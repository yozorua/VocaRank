import NextAuth, { AuthOptions } from "next-auth";
import GoogleProvider from "next-auth/providers/google";
import { INTERNAL_API_URL } from '@/lib/serverApi';

export const authOptions: AuthOptions = {
    providers: [
        GoogleProvider({
            clientId: process.env.AUTH_GOOGLE_ID as string,
            clientSecret: process.env.AUTH_GOOGLE_SECRET as string,
        }),
    ],
    session: {
        strategy: "jwt",
    },
    callbacks: {
        async jwt({ token, account, trigger, session }) {
            // Handle active session updates (e.g. from the Profile Page)
            if (trigger === "update" && session) {
                if (session.name) token.name = session.name;
                if (session.email) token.email = session.email;
                if (session.picture) token.picture = session.picture;
            }

            // Detect and evict expired FastAPI tokens so the session correctly
            // reflects that the user needs to sign in again (happens when the
            // NextAuth session outlives the stored API JWT).
            if (token.apiToken && !account) {
                try {
                    const [, payload64] = (token.apiToken as string).split('.');
                    const { exp } = JSON.parse(Buffer.from(payload64, 'base64url').toString());
                    if (typeof exp === 'number' && exp * 1000 < Date.now()) {
                        delete (token as any).apiToken;
                    }
                } catch { /* ignore malformed token */ }
            }

            // When user first signs in, send Google token to our backend
            if (account && account.provider === "google" && account.id_token) {
                try {
                    // We need to use internal URL if fetching server-side
                    const baseUrl = INTERNAL_API_URL;
                    const res = await fetch(`${baseUrl}/auth/google`, {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json",
                        },
                        body: JSON.stringify({ id_token: account.id_token }),
                    });

                    if (res.ok) {
                        const data = await res.json();
                        token.apiToken = data.access_token;

                        // Fetch the actual VocaRank profile to override Google's stale cache on sign-in
                        const profileRes = await fetch(`${baseUrl}/auth/me`, {
                            headers: { 'Authorization': `Bearer ${token.apiToken}` }
                        });
                        if (profileRes.ok) {
                            const profileData = await profileRes.json();
                            if (profileData.name) token.name = profileData.name;
                            if (profileData.picture_url) token.picture = profileData.picture_url;
                            if (profileData.id) token.userId = profileData.id;
                            token.isAdmin = profileData.is_admin ?? false;
                            token.isEditor = profileData.is_editor ?? false;
                        }

                    } else {
                        console.error("Backend auth failed:", await res.text());
                    }
                } catch (error) {
                    console.error("Fetch to backend failed during auth:", error);
                }
            }
            return token;
        },
        async session({ session, token }) {
            // Make the API token available to the client session
            if (token && token.apiToken) {
                session.apiToken = token.apiToken as string;
            }
            if (token && token.userId) {
                (session as any).userId = token.userId as number;
            }
            if (token) {
                (session as any).isAdmin = token.isAdmin as boolean ?? false;
                (session as any).isEditor = token.isEditor as boolean ?? false;
            }
            // Bind VocaRank customizations
            if (token.name && session.user) session.user.name = token.name;
            if (token.picture && session.user) session.user.image = token.picture as string;

            return session;
        },
    },
    secret: process.env.AUTH_SECRET,
};

const handler = NextAuth(authOptions);

export { handler as GET, handler as POST };
