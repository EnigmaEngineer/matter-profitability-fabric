// Loads the semantic model with Microsoft's own object model, which is what Fabric and Power
// BI use to read TMDL. It resolves every name between objects. It does not read the DAX.
//
//     dotnet fsi scripts/check_tmdl.fsx
#r "nuget: Microsoft.AnalysisServices, 19.114.0"

open System.IO
open Microsoft.AnalysisServices.Tabular

let folder = Path.Combine(__SOURCE_DIRECTORY__, "../fabric/sm_matter.SemanticModel/definition")
let model = TmdlSerializer.DeserializeDatabaseFromFolder(folder).Model

let isDirectLake (p: Partition) =
    match p.Source with
    | :? EntityPartitionSource as s -> p.Mode = ModeType.DirectLake && not (isNull s.ExpressionSource)
    | _ -> false

let problems =
    [ for e in model.Validate().Errors do
          e.Message
      for t in model.Tables do
          for p in t.Partitions do
              if not (isDirectLake p) then
                  $"{t.Name} is not a Direct Lake table with a source"
      for r in Seq.cast<SingleColumnRelationship> model.Relationships do
          if r.FromColumn.DataType <> r.ToColumn.DataType then
              $"{r.Name} joins {r.FromColumn.DataType} to {r.ToColumn.DataType}"
      for role in model.Roles do
          for p in role.TablePermissions do
              if System.String.IsNullOrWhiteSpace p.FilterExpression then
                  $"{role.Name} names {p.Name} and filters nothing in it" ]

let measures = model.Tables |> Seq.sumBy (fun t -> t.Measures.Count)

for p in problems do
    eprintfn "%s" p

printfn "%d tables, %d measures" model.Tables.Count measures
printfn "%d relationships, %d role filters" model.Relationships.Count (model.Roles |> Seq.sumBy (fun r -> r.TablePermissions.Count))
printfn "%d problems" problems.Length
exit (min problems.Length 1)
