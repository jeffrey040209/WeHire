export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8012";

export type Identity = { id: number; email: string; roles: string[]; is_admin: boolean;
  first_name?: string | null; last_name?: string | null; phone?: string | null; name?: string | null; profile_complete?: boolean;
  /** Staff work details from Settings. */
  job_title?: string | null; department?: string | null;
  /** Photo version (changes with the photo); null when there is none. */
  photo?: number | null };

/** The signed-in person's own photo URL, or null. The version keeps a cached copy from going stale. */
export function photoUrl(user: Pick<Identity, "photo">) {
  return user.photo ? `${API_URL}/auth/photo?v=${user.photo}` : null;
}
