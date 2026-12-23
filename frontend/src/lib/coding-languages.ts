/** Languages staff can pick for a level's coding question. logo: a Devicon SVG in /brand/languages (licence beside
 * them); null shows a plain database icon. The value saved is the name; anything else typed under Other is kept as is. */
export type CodingLanguageGroup = "Languages" | "Query languages" | "Frameworks";
/** dimInDark marks a logo too dark to read on the dark-mode panel; it is lightened there. */
export type CodingLanguageOption = {
  name: string; logo: string | null; group: CodingLanguageGroup; aliases?: string[]; dimInDark?: boolean;
};

const logo = (file: string) => `/brand/languages/${file}.svg`;

export const CODING_LANGUAGES: CodingLanguageOption[] = [
  { name: "Python", logo: logo("python"), group: "Languages", aliases: ["py"] },
  { name: "JavaScript", logo: logo("javascript"), group: "Languages", aliases: ["js"] },
  { name: "TypeScript", logo: logo("typescript"), group: "Languages", aliases: ["ts"] },
  { name: "Java", logo: logo("java"), group: "Languages" },
  { name: "C#", logo: logo("csharp"), group: "Languages", aliases: ["csharp", "c sharp"] },
  { name: "C++", logo: logo("cplusplus"), group: "Languages", aliases: ["cpp"] },
  { name: "C", logo: logo("c"), group: "Languages" },
  { name: "PHP", logo: logo("php"), group: "Languages" },
  { name: "Go", logo: logo("go"), group: "Languages", aliases: ["golang"] },
  { name: "Kotlin", logo: logo("kotlin"), group: "Languages" },
  { name: "Swift", logo: logo("swift"), group: "Languages" },
  { name: "SQL", logo: null, group: "Query languages", aliases: ["sql coding"] },
  { name: "MySQL", logo: logo("mysql"), group: "Query languages", dimInDark: true },
  { name: "PostgreSQL", logo: logo("postgresql"), group: "Query languages", aliases: ["postgres"] },
  { name: "PL/SQL", logo: logo("plsql"), group: "Query languages", aliases: ["plsql", "oracle"] },
  { name: "MongoDB", logo: logo("mongodb"), group: "Query languages", aliases: ["mongo"] },
  { name: "React", logo: logo("react"), group: "Frameworks", aliases: ["reactjs", "react.js"] },
  { name: "Node.js", logo: logo("nodejs"), group: "Frameworks", aliases: ["node", "nodejs"] },
  { name: "Spring Boot", logo: logo("spring-boot"), group: "Frameworks", aliases: ["spring", "springboot"] },
];

export const CODING_LANGUAGE_GROUPS: CodingLanguageGroup[] = ["Languages", "Query languages", "Frameworks"];

/** The listed language a saved value names (by name or a common alias, ignoring case), or null for Other text. */
export function findCodingLanguage(value: string) {
  const wanted = value.trim().toLowerCase();
  if (!wanted) return null;
  return CODING_LANGUAGES.find(l => l.name.toLowerCase() === wanted || l.aliases?.includes(wanted)) ?? null;
}
